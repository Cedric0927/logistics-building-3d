"""Photo-guided exterior approximation; dimensions and hidden elevations are inferred.

Run with Blender --background --factory-startup --python this-file.py.
Geometry, UVs, and reusable textures are generated locally; no remote modeling service.
"""
import bpy
import math
import random
import struct
import zlib
import json
import sys
from pathlib import Path
from collections import defaultdict
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parent
random.seed(19)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.context.preferences.filepaths.save_version = 0
bpy.context.preferences.filepaths.file_preview_type = 'NONE'

def png(path, width, height, pixel):
    def chunk(tag, data):
        return struct.pack('!I', len(data)) + tag + data + struct.pack('!I', zlib.crc32(tag + data) & 0xffffffff)
    raw = b''.join(b'\0' + bytes(c for x in range(width) for c in pixel(x, y)) for y in range(height))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))
def tile_pixel(x, y):
    grout = x % 16 == 0 or y % 32 == 0
    n = random.randint(-4, 4) + ((x//16*17+y//32*3)%11-5)
    base = 166 if grout else 219
    return (base+n,base+n,base+2+n)

def glass_pixel(x,y):
    sky = y/255
    reflection=math.cos(math.tau*x/256)*7+math.sin(math.tau*(x*2+y)/256)*5
    reflection+=min(0,(y-165)/6) if y>130 else 0
    return (int(26+reflection*.4),int(126-56*sky+reflection),int(172-70*sky+reflection))

png(ROOT / 'facade-tiles.png', 512, 512, tile_pixel)
png(ROOT / 'glass-reflection.png', 256, 256, glass_pixel)

materials = {}
def mat(name, color, rough=.65, metal=0, texture=None, emission=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*color, 1)
    s = m.node_tree.nodes.get('Principled BSDF')
    s.inputs['Base Color'].default_value = (*color, 1)
    s.inputs['Roughness'].default_value = rough
    s.inputs['Metallic'].default_value = metal
    if texture:
        t = m.node_tree.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(str(ROOT / texture))
        t.image.pack()
        m.node_tree.links.new(t.outputs['Color'], s.inputs['Base Color'])
    if emission:
        s.inputs['Emission Color'].default_value = (*color, 1)
        s.inputs['Emission Strength'].default_value = emission
    materials[name] = m
    return name

TILE = mat('Ivory ceramic mosaic', (.73, .72, .69), texture='facade-tiles.png')
ROOF = mat('Roof weathered concrete', (.43, .47, .46))
BLUE = mat('Blue aluminum frames', (.015, .10, .19), .32, .45)
GLASS = mat('Reflective blue glazing', (.08, .26, .37), .23, .25, 'glass-reflection.png')
GLASS_DARK = mat('Unlit ground floor glazing', (.018, .04, .055), .38, .2)
METAL = mat('Galvanized silver', (.49, .56, .56), .4, .65)
DARK = mat('Charcoal steel', (.045, .065, .071), .5, .3)
BLACK = mat('Van graphite paint', (.025, .036, .042), .27, .55)
WHITE = mat('Truck warm white', (.77, .79, .77), .4, .1)
TYRE = mat('Rubber', (.018, .022, .024), .95)
RED = mat('Red LED', (.95, .035, .018), .5, 0, emission=1.8)
GREEN = mat('Green LED', (.12, .65, .13), .5, 0, emission=1.2)
YELLOW = mat('Safety yellow', (.95, .63, .035), .65)
LINE = mat('Road marking warm white', (.87, .86, .78), .9)
RIM = mat('Wheel rim', (.37, .40, .4), .4, .65)

geometry = defaultdict(lambda: [[], []])
def poly(name, material, verts, faces):
    v, f = geometry[(name, material)]
    n = len(v)
    v.extend(verts)
    f.extend(tuple(n + i for i in face) for face in faces)

def box(name, center, size, material, angle=0):
    x, y, z = center
    sx, sy, sz = (a / 2 for a in size)
    co, si = math.cos(angle), math.sin(angle)
    verts = [(x+a*co-b*si, y+a*si+b*co, z+c) for a,b,c in [(-sx,-sy,-sz),(sx,-sy,-sz),(sx,sy,-sz),(-sx,sy,-sz),(-sx,-sy,sz),(sx,-sy,sz),(sx,sy,sz),(-sx,sy,sz)]]
    poly(name, material, verts, [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])

def tube(name, a, b, radius, material, sides=8):
    a, b = Vector(a), Vector(b)
    direction = (b-a).normalized()
    basis = direction.cross(Vector((0,0,1)))
    if basis.length < .01:
        basis = direction.cross(Vector((0,1,0)))
    u = basis.normalized() * radius
    v = direction.cross(u).normalized() * radius
    verts = [tuple(p + u*math.cos(i*math.tau/sides) + v*math.sin(i*math.tau/sides)) for p in (a,b) for i in range(sides)]
    faces = [tuple(reversed(range(sides))),tuple(range(sides,2*sides))] + [(i,(i+1)%sides,(i+1)%sides+sides,i+sides) for i in range(sides)]
    poly(name, material, verts, faces)

def prism(name, outline, bottom, top, material):
    n = len(outline)
    verts = [(x,y,z) for z in (bottom,top) for x,y in outline]
    poly(name, material, verts, [tuple(reversed(range(n))),tuple(range(n,2*n))] + [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)])

def round_outline(x0, x1, y0, y1, radius):
    points=[]
    for x,y,start in [(x1-radius,y1-radius,0),(x0+radius,y1-radius,90),(x0+radius,y0+radius,180),(x1-radius,y0+radius,270)]:
        for i in range(9):
            a=math.radians(start+i*90/8)
            points.append((x+radius*math.cos(a),y+radius*math.sin(a)))
    return points

def text(name, body, location, size, material, rotation=(math.pi/2,0,0), font=None):
    curve=bpy.data.curves.new(name,'FONT')
    curve.body=body
    curve.size=size
    curve.align_x='CENTER'
    curve.align_y='CENTER'
    curve.extrude=.006
    if font:
        curve.font=font
    obj=bpy.data.objects.new(name,curve)
    bpy.context.collection.objects.link(obj)
    obj.location=location
    obj.rotation_euler=rotation
    obj.data.materials.append(materials[material])
    return obj

font_candidates = [
    Path('C:/Windows/Fonts/msyh.ttc'),
    Path('C:/Windows/Fonts/simhei.ttf'),
    Path('/System/Library/Fonts/PingFang.ttc'),
    Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'),
    Path('/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc'),
]
if '--font' in sys.argv:
    font_candidates.insert(0, Path(sys.argv[sys.argv.index('--font') + 1]))
font_path = next((p for p in font_candidates if p.is_file()), None)
FONT = bpy.data.fonts.load(str(font_path)) if font_path else None

# World coordinates in metres, street at negative Y. Gate offsets are estimates.
GATES=(-137,48)
INK=mat('Sign ink',(.014,.026,.039),.32,.22)
PAINT=mat('Red enamel',(.62,.012,.008),.42)
CHROME=mat('Stainless handrails',(.73,.80,.84),.19,.83)
CANOPY=mat('Marine blue cladding',(.045,.20,.29),.48,.38)
# Segmented ring, lettering and registration dot. Sign local +X runs left to right.
def badge(name,center,r,colour=INK,east=False):
    def point(u,v,d=0):
        x,y,z=center
        return (x+d,y+r*u,z+r*v) if east else (x+r*u,y-d,z+r*v)
    for i in range(64):
        if i%16 in (7,8):continue
        def rim(k):return point(.91*math.cos(k*math.tau/64),.91*math.sin(k*math.tau/64))
        tube(name+' / ring',rim(i),rim(i+1),.083*r,colour)
    text(name+' / letters','SF',point(-.05,0,.015),1.32*r,colour,(math.pi/2,0,math.pi/2 if east else 0))
    tube(name+' / red dot',point(.46,.02),point(.46,.02,.03),r*.09,PAINT,12)

def concrete(x,y):
    tone=random.randint(-10,10)+round(3*math.sin(y*.11)+2*math.cos(x*.08))
    if x==0 or y==0:tone-=28
    return tuple(v+tone for v in (189,187,179))
png(ROOT/'concrete.png',512,512,concrete)
GROUND=mat('Jointed concrete',(.48,.46,.4),.95,texture='concrete.png')
box('Site / foundation',(-44,21.5,-.22),(228,102,.42),GROUND)
box('Main / upper three storeys', (-1,0,10.30), (53,12,11.6), TILE)
box('Main / loading hall back wall', (-1,4.2,2.15), (53,3.6,4.3), ROOF)
box('Main / loading platform', (-1,-2.15,.31), (53,9,.6), ROOF)
box('Main / roof surface',(-1,0,16.15),(53.3,12.3,.18),ROOF)
for y in (-6.05,6.05):
    box('Main / parapet',(-1,y,16.45),(53.5,.22,.65),TILE)

# Left rounded stair tower, taller and slightly forward of main facade.
left=round_outline(-39,-27,-7.9,6,2.0)
prism('Center / rounded entrance tower',left,0,18,TILE)
prism('Center / roof',left,18,18.2,ROOF)
box('Center / plinth',(-33,-.4,.38),(12.1,13.4,.65),ROOF)

# Rounded right tower with the two tall blue window columns and facade badge.
right=round_outline(25.5,34.5,-7.9,6.1,1.8)
prism('Right / rounded corner tower',right,0,16.7,TILE)
prism('Right / roof',right,16.7,16.9,ROOF)
box('Right / inset doorway',(29.5,-7.94,1.85),(2.6,.10,3.6),GLASS_DARK)
box('Right / entrance frame',(29.5,-8.04,3.72),(3.7,.4,.18),METAL)
for x in (28.12,30.88):
    box('Right / door jamb',(x,-8.03,1.85),(.11,.14,3.65),METAL)
tube('Right / door split',(29.5,-8.1,0),(29.5,-8.1,3.6),.035,METAL)

def front_window(section, x, y, z, w=1.65, h=2.0, tall=False, opened=False):
    box(section+' / recess',(x,y+.015,z),(w+.20,.09,h+.2),DARK)
    box(section+' / glazing',(x,y-.045,z),(w,.06,h),GLASS)
    t=.055
    split=[0] if tall else [-w*.23,w*.23]
    for dx in [-w/2,w/2]+split:
        box(section+' / blue frames',(x+dx,y-.11,z),(t,.095,h+.065),BLUE)
    levels=[-.5,-.25,0,.25,.5] if tall else [-.5,-.26,.26,.5]
    for dz in levels:
        box(section+' / blue frames',(x,y-.12,z+dz*h),(w+.055,.09,t),BLUE)
    box(section+' / sill',(x,y-.10,z-h/2-.045),(w+.12,.17,.055),METAL)
    if opened:
        # Top hinge and tilted centre sash.
        pts=[(x+dx*w,y-.18-depth,z+dz*h) for dx,dz,depth in
             ((-.21,.245,0),(-.21,-.20,.38),(.21,-.20,.38),(.21,.245,0))]
        poly(section+' / open casement',GLASS,pts,[(0,1,2,3)])
        for i in range(4):
            tube(section+' / open casement edge',pts[i],pts[(i+1)%4],.03,BLUE)

xs=[-24.8+i*4.13 for i in range(13)]
for row,z in enumerate((6.6,10.05,13.5)):
    for col,x in enumerate(xs):
        front_window('Front / windows level '+str(row+1),x,-6.10,z,w=1.65,h=2.05,opened=(row,col) in {(0,8),(0,9),(1,10),(2,7)})
    for col,x in enumerate((28.2,30.05)):
        front_window('Right / tall windows',x,-7.98,z,w=1.28,h=2.8,tall=True)

# Slightly projecting horizontal service gutters and floor joints.
for z in (4.58,8.29,11.76):
    box('Front / floor joint',(-1,-6.15,z),(53.1,.14,.065),ROOF)
box('Front / continuous rain gutter',(-1,-6.42,11.66),(53.1,.34,.14),DARK)
box('Front / gutter silver edge',(-1,-6.59,11.60),(53.1,.05,.065),METAL)
for x in xs:
    tube('Front / gutter brackets',(x,-6.1,11.78),(x,-6.52,11.48),.028,DARK)
for x in (-27.3,25.4):
    tube('Front / downpipes',(x,-6.33,.65),(x,-6.33,16.3),.065,METAL)

# Open loading hall: deep openings, front columns, doorway panels, LED signs.
for x in [-27.5+i*4.42 for i in range(13)]:
    box('Loading / columns',(x,-5.7,2.32),(.33,.62,4.08),TILE)
for i in range(12):
    x=-25.3+i*4.42
    section=f'Loading / bay {i+1:02d}'
    box(section+' / dark opening',(x,-3.15,2.05),(3.85,.08,3.35),GLASS_DARK)
    for dx in (-1.76,1.76):
        box(section+' / door guides',(x+dx,-3.28,2.05),(.075,.12,3.4),METAL)
        for z in (.85,1.65,2.45,3.25):
            box(section+' / safety bands',(x+dx,-3.36,z),(.08,.045,.23),RED)
    box(section+' / LED backing',(x,-8.18,4.07),(3.48,.18,.39),DARK)
    text(section+' / bay sign',f'卸货区 {i+1:02d}' if FONT else f'DOCK {i+1:02d}',(x,-8.29,4.07),.24,RED if i<9 else GREEN,font=FONT)
    box(section+' / bumper',(x,-6.77,.50),(1.5,.24,.25),DARK)
    box(section+' / dock step',(x,-7.03,.22),(3.5,.5,.25),ROOF)

# Canopy: thin corrugated roof, fascia, brackets, drain and wall services.
box('Loading / canopy',(-1,-7,4.55),(53.6,2.2,.14),CANOPY)
box('Loading / canopy front fascia',(-1,-8.08,4.42),(53.8,.14,.27),DARK)
for i in range(80):
    box('Loading / canopy seams',(-27.5+i*.67,-7,4.65),(.025,2.1,.035),ROOF)
for x in (-25,-17,-9,-1,7,15,23):
    tube('Loading / canopy diagonal stays',(x,-6.1,5.33),(x,-8.05,4.57),.035,METAL)
    tube('Loading / conduit',(x,-6.22,5.17),(x+2.8,-6.22,5.17),.025,DARK)

for i,x in enumerate((-26,-14,5,17,21)):
    z=5.1 if i%2 else 5.3
    box('Services / AC housings',(x,-6.47,z),(.85,.48,.56),WHITE)
    tube('Services / AC fan surrounds',(x-.13,-6.73,z),(x-.13,-6.76,z),.19,DARK,20)
    tube('Services / AC fan hubs',(x-.13,-6.77,z),(x-.13,-6.80,z),.055,METAL,12)
    for k in range(5):
        a=k*math.tau/5
        tube('Services / fan blades',(x-.13,-6.79,z),(x-.13+.16*math.cos(a),-6.79,z+.16*math.sin(a)),.019,METAL,5)
    for dz in (-.17,-.08,.01,.10,.19):
        box('Services / AC grille',(x+.23,-6.73,z+dz),(.23,.03,.025),METAL)
for x in (-22,-5,12):
    box('Services / wall vent',(x,-6.18,8.8),(.54,.1,.3),METAL)
    for z in (8.71,8.79,8.87):
        box('Services / vent slats',(x,-6.25,z),(.44,.025,.025),DARK)

# Roof safety rails, telecom pole and guy wires are conspicuous in the reference.
for y in (-6.03,6.03):
    for z in (16.95,17.18):
        tube('Roof / main rails',(-27.4,y,z),(25.5,y,z),.024,METAL)
    for i in range(93):
        x=-27.4+i*.575
        tube('Roof / main balusters',(x,y,16.73),(x,y,17.18),.016,METAL,5)
for x in (-27.4,25.45):
    for y in range(-5,7):
        tube('Roof / side rails',(x,y,16.73),(x,y,17.18),.02,METAL)
    tube('Roof / side rails',(x,-6,17.18),(x,6,17.18),.025,METAL)
for outline,z in ((right,17.1),(left,18.4)):
    for i,a in enumerate(outline):
        b=outline[(i+1)%len(outline)]
        tube('Roof / curved tower rail',(*a,z+.35),(*b,z+.35),.025,METAL)
        tube('Roof / curved tower posts',(*a,z-.05),(*a,z+.35),.018,METAL)
tube('Roof / mast',(-14,1,16.2),(-14,1,24),.075,METAL,12)
tube('Roof / antenna',(-14,1,23),(-14,1,25),.028,DARK)
box('Roof / antenna panel',(-13.76,1,23.1),(.16,.3,1.25),WHITE)
for anchor in ((-22,-4,16.4),(-6,4,16.4),(-17,5,16.4)):
    tube('Roof / guy wires',(-14,1,22.7),anchor,.012,DARK,5)
for z in (17.2,18.2,19.2):
    for x in (-12.2,-10.6):
        tube('Roof / lattice antenna',(x,1,z),(x,1,z+1),.025,METAL)
    tube('Roof / lattice antenna',(-12.2,1,z),(-10.6,1,z+1),.018,METAL)
    tube('Roof / lattice antenna',(-10.6,1,z),(-12.2,1,z+1),.018,METAL)
for x in (-2,9,23,32):
    tube('Roof / small aerials',(x,2,16.4),(x,2,18.6),.035,METAL)
box('Roof / rooftop access', (20,3.4,17.5),(6,4,2.4),TILE)
box('Roof / rooftop access cap',(20,3.4,18.75),(6.2,4.2,.12),METAL)

badge('Right / circular SF emblem',(32.24,-8.05,14.20),1.30)

# Inferred hidden elevations, intentionally lower-detail than photographed facade.
for row,z in enumerate((6.6,10.05,13.5)):
    for x in range(-24,26,5):
        # Rear plane, rotated window assembly.
        box('Rear / inferred glazing',(x,6.10,z),(1.5,.06,1.9),GLASS)
        for dx in (-.77,0,.77):
            box('Rear / inferred frames',(x+dx,6.17,z),(.07,.12,2),BLUE)
        for dz in (-.97,.97,.2):
            box('Rear / inferred frames',(x,6.17,z+dz),(1.6,.12,.07),BLUE)
for x in (-20,0,20):
    box('Rear / service doors',(x,6.13,1.65),(2.3,.10,3),DARK)

# Yard markings and a few simple vehicles give scale without copying people.

box('Yard / stop line',(0,-9.3,.015),(65,.09,.02),LINE)
box('Yard / lane edge',(0,-24.4,.015),(69,.09,.02),LINE)
for x in (-20,-3,14):
    y=-22
    box('Yard / arrows',(x,y,.023),(.20,2.8,.025),LINE)
    poly('Yard / arrows',LINE,[(x-.75,y+1,.038),(x+.75,y+1,.038),(x,y+2,.038)],[(0,1,2)])

def vehicle(name,x,y,kind='van',angle=0):
    # Local vehicle longitudinal axis Y, cab faces negative Y.
    def p(a,b,c):
        return (x+a*math.cos(angle)-b*math.sin(angle),y+a*math.sin(angle)+b*math.cos(angle),c)
    def vbox(part,c,size,material):
        box(name+' / '+part,p(*c),size,material,angle)
    truck=kind=='truck'
    length=6.1 if truck else 5.1
    if truck:
        for dx in (-1.23,1.23):
            for k in range(19):
                vbox('cargo side ribs',(dx,-1.12+k*.217,2.15),(.045,.02,2.7),METAL)
        for h in (.90,.98,1.06,1.14,1.22):
            vbox('grille insert',(0,-2.87,h),(1.23,.05,.048),DARK)
        vbox('cab header',(0,-2.16,2.42),(2.12,1.36,.33),WHITE)
        for dx in (-.77,.77):
            vbox('windscreen pillar',(dx,-2.905,1.95),(.045,.05,.88),WHITE)
    vbox('chassis',(0,0,.57),(2.05,length,.27),DARK)
    if truck:
        vbox('cargo',(0,.9,2.15),(2.45,4.3,2.8),WHITE)
        for xx in (-1.235,1.235):
            for yy in (-1,3):
                tube(name+' / cargo trim',p(xx,yy,.8),p(xx,yy,3.55),.025,METAL)
        vbox('cab',(0,-2,1.4),(2.15,1.7,1.72),WHITE)
        vbox('windshield',(0,-2.87,1.98),(1.84,.04,.74),GLASS_DARK)
    else:
        vbox('body',(0,0,1.55),(2.05,length,1.9),BLACK)
        vbox('roof',(0,.15,2.55),(1.95,length-.35,.22),BLACK)
        vbox('windshield',(0,-length/2-.025,2.02),(1.84,.045,.85),GLASS_DARK)
        for xx in (-1.04,1.04):
            vbox('side glazing',(xx,-.10,2.07),(.035,length-.8,.62),GLASS_DARK)
            vbox('sliding door track',(xx,.5,1.31),(.045,2.1,.035),METAL)
            vbox('door handle',(xx,-.45,1.35),(.045,.27,.055),METAL)
    for xx in (-1.05,1.05):
        for yy in (-length*.32,length*.32):
            tube(name+' / tyres',p(xx-.14,yy,.56),p(xx+.14,yy,.56),.48,TYRE,20)
            outside=xx+(.155 if xx>0 else -.155)
            tube(name+' / rims',p(outside,yy,.56),p(outside+(.025 if xx>0 else -.025),yy,.56),.27,RIM,16)
    vbox('front bumper',(0,-length/2-.08,.78),(2.06,.15,.22),DARK)
    for xx in (-.77,.77):
        vbox('headlights',(xx,-length/2-.09,1.13),(.35,.05,.24),WHITE)
        vbox('mirror',(xx*1.5,-length*.3,1.95),(.18,.32,.3),BLACK)
    vbox('plate',(0,-length/2-.17,.79),(.52,.02,.17),BLUE)

vehicle('Vehicle 01 / black delivery van',-15,-10.4)
vehicle('Vehicle 02 / black delivery van',-8.2,-10.4)
vehicle('Vehicle 03 / white box truck',1.6,-11.1,'truck')
vehicle('Vehicle 04 / foreground van',25,-18.3,angle=math.radians(65))

# Safety posts, cart, small loading bay equipment and fence at yard edges.
for x in (-29.0,-27.2,33,35):
    box('Yard / safety bollards',(x,-10,.53),(.38,.38,1.05),YELLOW)
    for z in (.25,.65):
        box('Yard / bollard bands',(x,-10,z),(.40,.40,.14),DARK)
for x in (-22.5,11,20):
    box('Loading / parcels',(x,-7.9,.8),(.7,.7,.8),ROOF)

# Left wing and pedestrian access, guided by the two additional bridge photos.
# Original right-wing coordinates and animated loading bay remain unchanged.
def bridge_pixel(x, y):
    x, y = x % 128, y % 128
    d = min(abs(x-y), abs(x+y-127))
    edge = min(x,y,127-x,127-y)
    value = 148 if edge < 2 or d < 2 else 78 + (20 if x > y else 0) + (16 if x+y > 127 else 0) + (19 if (x+y)%5==0 else 0)
    value += 5 if (x*3+y*5) % 11 < 3 else -3
    return (value, value+2, value+1)
png(ROOT/'bridge-pavers.png',512,512,bridge_pixel)
PAVER=mat('Dark diamond anti-slip bridge pavers',(.22,.24,.23),.94,texture='bridge-pavers.png')
ORANGE=mat('Orange bridge safety signs',(.94,.29,.035),.56)
SIGNWHITE=mat('White safety lettering',(.94,.96,.94),.5)

# A matching four-storey left wing. Its unseen depth follows the original wing.
box('LeftWing / upper storeys',(-65.5,0,10.30),(53,12,11.6),TILE)
box('LeftWing / hall rear wall',(-65.5,4.2,2.15),(53,3.6,4.3),ROOF)
box('LeftWing / loading platform',(-65.5,-2.15,.31),(53,9,.6),ROOF)
box('LeftWing / roof',(-65.5,0,16.15),(53.3,12.3,.18),ROOF)
for y in (-6.05,6.05):
    box('LeftWing / parapet',(-65.5,y,16.45),(53.5,.22,.65),TILE)
    for z in (16.95,17.18):
        tube('LeftWing / roof rails',(-92,y,z),(-39,y,z),.024,METAL)
    for i in range(93):
        x=-92+i*.575
        tube('LeftWing / roof balusters',(x,y,16.73),(x,y,17.18),.016,METAL,5)
left_xs=[x-64.5 for x in xs]
for row,z in enumerate((6.6,10.05,13.5)):
    for col,x in enumerate(left_xs):
        front_window('LeftWing / windows level '+str(row+1),x,-6.10,z,w=1.65,h=2.05,opened=(row,col) in {(0,2),(1,5),(2,9)})
        box('LeftWing / rear glazing',(x,6.10,z),(1.5,.06,1.9),GLASS)
        for dx in (-.77,0,.77):
            box('LeftWing / rear frames',(x+dx,6.17,z),(.07,.12,2),BLUE)
        for dz in (-.97,.97,.2):
            box('LeftWing / rear frames',(x,6.17,z+dz),(1.6,.12,.07),BLUE)
for z in (4.58,8.29,11.76):
    box('LeftWing / floor joints',(-65.5,-6.15,z),(53.1,.14,.065),ROOF)
box('LeftWing / service gutter',(-65.5,-6.42,11.66),(53.1,.34,.14),DARK)
box('LeftWing / gutter edge',(-65.5,-6.59,11.6),(53.1,.05,.065),METAL)
for x in left_xs:
    tube('LeftWing / gutter brackets',(x,-6.1,11.78),(x,-6.52,11.48),.028,DARK)
for x in (-91.5,-39.2):
    tube('LeftWing / downpipes',(x,-6.33,.65),(x,-6.33,16.3),.065,METAL)
for i in range(13):
    box('LeftWing / loading columns',(-92+i*4.42,-5.7,2.32),(.33,.62,4.08),TILE)
for i in range(12):
    x=-89.8+i*4.42
    section=f'LeftWing / loading bay {i+13:02d}'
    box(section+' / dark opening',(x,-3.15,2.05),(3.85,.08,3.35),GLASS_DARK)
    for dx in (-1.76,1.76):
        box('LeftWing / dock guides',(x+dx,-3.28,2.05),(.075,.12,3.4),METAL)
        for z in (.85,1.65,2.45,3.25):
            box('LeftWing / dock safety bands',(x+dx,-3.36,z),(.08,.045,.23),RED)
    box('LeftWing / dock signs backing',(x,-8.18,4.07),(3.48,.18,.39),DARK)
    text(section+' / identifier',f'卸货区 {i+13:02d}' if FONT else f'DOCK {i+13:02d}',(x,-8.29,4.07),.24,RED,font=FONT)
    box('LeftWing / dock bumpers',(x,-6.77,.50),(1.5,.24,.25),DARK)
    box('LeftWing / dock steps',(x,-7.03,.22),(3.5,.5,.25),ROOF)
box('LeftWing / canopy',(-65.5,-7,4.55),(53.6,2.2,.14),CANOPY)
box('LeftWing / canopy fascia',(-65.5,-8.08,4.42),(53.8,.14,.27),DARK)
for i in range(80):
    box('LeftWing / canopy seams',(-92+i*.67,-7,4.65),(.025,2.1,.035),ROOF)
for x in (-90,-82,-74,-66,-58,-50,-42):
    tube('LeftWing / canopy stays',(x,-6.1,5.33),(x,-8.05,4.57),.035,METAL)
    box('LeftWing / air conditioners',(x,-6.48,5.2),(.85,.48,.56),WHITE)
    tube('LeftWing / AC fans',(x,-6.73,5.2),(x,-6.77,5.2),.19,DARK,16)
    for dz in (-.17,-.08,.01,.10,.19):
        box('LeftWing / AC grille',(x+.23,-6.73,5.2+dz),(.23,.03,.025),METAL)
outer=round_outline(-100.5,-92,-7.9,6.1,1.7)
prism('LeftWing / outer rounded tower',outer,0,17,TILE)
prism('LeftWing / outer tower roof',outer,17,17.18,ROOF)
for z in (6.6,10.05,13.5):
    for x in (-98,-95.5):
        front_window('LeftWing / outer tall windows',x,-7.98,z,w=1.3,h=2.8,tall=True)
for i,a in enumerate(outer):
    b=outer[(i+1)%len(outer)]
    tube('LeftWing / outer roof rails',(*a,17.6),(*b,17.6),.025,METAL)
    tube('LeftWing / outer roof posts',(*a,17.16),(*a,17.6),.018,METAL)
box('LeftWing / outer entrance',(-96.3,-7.99,1.7),(2.7,.12,3.2),GLASS_DARK)
# A recessed run of windows continues past the intermediate stair tower in photo 2.
# The number of bays and depth of the west return remain provisional.
west_end=-129.65
box('West / office extension',(-110.825,0,10.3),(20.65,12,11.6),TILE)
box('West / parapet',(-110.825,-5.96,16.40),(20.65,.2,.65),TILE)
box('West / roof',(-110.825,0,16.18),(20.65,12,.19),ROOF)
box('West / recessed ground floor',(-110.825,.9,2.25),(20.65,10.2,4.5),ROOF)
box('West / service canopy',(-110.825,-6.12,4.55),(20.65,4.05,.16),CANOPY)
box('West / cornice',(-110.825,-6.42,11.66),(20.65,.34,.14),DARK)
for i in range(5):
    x=-102.565-4.13*i
    for z in (6.6,10.05,13.5):
        front_window('West / windows',x,-6.1,z,1.65,2.05)
    box('West / recessed openings',(x,-4.28,2.1),(3.6,.10,3.65),GLASS_DARK)
    box('West / posts',(x-2,-5.7,2.25),(.28,.54,4.5),TILE)
# Only the street-facing corners are rounded. The square rear meets the hall.
end=[(-121.15,6),(west_end,6)]+[
    (x,y) for x,y in round_outline(west_end,-121.15,-7.9,6,1.7) if y<0
]
prism('West / terminal tower',end,0,17,TILE)
prism('West / roof cap',end,17,17.18,ROOF)
for z in (6.6,10.05,13.5):
    for x in (-125.65,-123.65):
        front_window('West / tower windows',x,-7.98,z,1.35,2.8,True)
    for y in (-3.8,.3,3.5):
        box('West / side glazing',(west_end-.04,y,z),(.08,1.1,1.85),GLASS)
badge('West / circular SF emblem',(-127.6,-8.04,14.2),1.28)
for z in (16.95,17.18):
    tube('West / roof rail',(-121.15,-6,z),(-100.5,-6,z),.025,METAL)
for i in range(37):
    x=-121.15+.57*i
    tube('West / balusters',(x,-6,16.7),(x,-6,17.18),.018,METAL,5)
for x in (-126,-95,-70,-48):
    box('LeftWing / roof access',(x,3,17.2),(3.6,3,1.8),TILE)
    box('LeftWing / roof access caps',(x,3,18.15),(3.8,3.2,.14),METAL)

box('LeftWing / stop line',(-66,-9.3,.015),(66,.09,.02),LINE)
box('LeftWing / lane edge',(-66,-24.4,.015),(66,.09,.02),LINE)
for x in (-89,-67,-51):
    box('LeftWing / direction arrows',(x,-22,.023),(.2,2.8,.025),LINE)
    poly('LeftWing / direction arrows',LINE,[(x-.75,-21,.038),(x+.75,-21,.038),(x,-20,.038)],[(0,1,2)])

# Central rounded lobby: bridge enters at the first upper-floor level.
for z in (10.95,14.55):
    for x in (-34.45,-31.55):
        front_window('Center / tall entrance windows',x,-7.98,z,w=2.05,h=2.8,tall=True)
box('Center / entry door glazing',(-33,-7.99,6.66),(4.26,.10,2.52),GLASS_DARK)
for x in (-35.2,-33,-30.8):
    box('Center / entry aluminum mullions',(x,-8.11,6.72),(.48,.25,2.64),METAL)
for x in (-34.1,-31.9):
    box('Center / paired doors',(x,-8.09,6.66),(.044,.06,2.52),METAL)
    for dx in (-.1,.1):
        tube('Center / door pulls',(x+dx,-8.19,6.35),(x+dx,-8.19,6.9),.019,CHROME)
box('Center / entry door header',(-33,-8.1,8.04),(4.8,.18,.13),METAL)
box('Center / SF entrance sign',(-33,-8.23,8.58),(6.6,.32,1.35),INK)
badge('Center / illuminated crest',(-34.07,-8.44,8.58),.44,SIGNWHITE)
text('Center / SF EXPRESS lettering','EXPRESS',(-32.64,-8.405,8.74),.40,SIGNWHITE)
text('Center / SF Chinese lettering','顺 丰 速 运' if FONT else 'LOGISTICS',(-32.64,-8.415,8.40),.24,SIGNWHITE,font=FONT)
box('Center / ground service entry',(-33,-7.99,1.65),(2.2,.10,3.1),GLASS_DARK)

# Elevated walkway, supported by columns and cross beams (estimated deck +5.40m).
DECK=5.4
box('Bridge / structural deck',(-33,-17.5,DECK-.17),(4.4,19,.34),ROOF)
box('Bridge / diamond walkway',(-33,-17.5,DECK+.016),(4.3,19,.03),PAVER)
for y in (-10.5,-22.8,-28.8):
    for x in (-34.85,-31.15):
        box('Bridge / concrete support piers',(x,y,(DECK-.32)/2),(.55,.60,DECK-.32),TILE)
    box('Bridge / cross beams',(-33,y,DECK-.35),(4.5,.48,.34),ROOF)
for x in (-35.12,-30.88):
    box('Bridge / edge stringers',(x,-18.5,DECK-.30),(.15,21,.25),DARK)

def handrail(name,a,b):
    # a/b are points on the walking surface; rails follow slope on stairs.
    for height,r in ((1.1,.048),(.55,.025),(.13,.021)):
        tube(name+' / rails',(a[0],a[1],a[2]+height),(b[0],b[1],b[2]+height),r,CHROME,10)
    distance=(Vector(b)-Vector(a)).length
    n=max(1,math.ceil(distance/.16))
    for i in range(n+1):
        t=i/n;p=Vector(a).lerp(Vector(b),t)
        tube(name+' / balusters',(p.x,p.y,p.z+.04),(p.x,p.y,p.z+1.1),.017,CHROME,6)
for x in (-35.16,-30.84):
    handrail('Bridge / stainless guardrails',(x,-8.2,DECK),(x,-27,DECK))

# Bridge approach: users see the right-hand lettering. Keep the outside face
# visible from the loading apron. The obscured characters are approximated.
legend='人人有责筑牢安全生产防线'
for i,char in enumerate(legend):
    y=-10.1-i*1.49
    box('Bridge / orange safety panels',(-30.84,y,DECK+.60),(.055,1.27,.83),ORANGE)
    for face,side in [('inside',-1),('outside',1)]:
        letter=char if side==-1 else legend[-1-i]
        text('Bridge / '+face+' legend '+str(i),letter if FONT else '!',(-30.84+side*.038,y,DECK+.60),.66,SIGNWHITE,rotation=(math.pi/2,0,side*math.pi/2),font=FONT)

# User-confirmed stair direction: west/up from the internal left door, U-turn, east/up to bridge.
# The bridge end itself is the upper landing, avoiding a second ground-level turn.
box('Stairs / upper landing',(-33,-28,DECK-.17),(4.4,2,.34),ROOF)
box('Stairs / upper landing pavers',(-33,-28,DECK+.016),(4.3,2,.03),PAVER)
handrail('Stairs / upper landing front',(-35.16,-29,DECK),(-30.84,-29,DECK))
handrail('Stairs / upper landing east',(-30.84,-29,DECK),(-30.84,-27,DECK))
handrail('Stairs / upper landing west tip',(-35.16,-29,DECK),(-35.16,-28.8,DECK))
STAIR_WIDTH=1.8
rise=(DECK-.08)/28
run=.34
mid=.08+14*rise
for flight,start_x,y0,direction,base in (('lower',-35.2,-30.65,-1,.08),('upper',-39.96,-27.9,1,mid)):
    for i in range(14):
        h=base+(i+1)*rise
        x=start_x+direction*(i+.5)*run
        box('Stairs / concrete treads / '+flight+' flight',(x,y0,h-.09),(run,STAIR_WIDTH,.18),ROOF)
        box('Stairs / anti-slip treads / '+flight+' flight',(x,y0,h+.013),(run-.015,STAIR_WIDTH-.05,.024),PAVER)
        box('Stairs / bright tread nosings',(x-direction*(run/2-.035),y0,h+.035),(.045,STAIR_WIDTH-.05,.018),METAL)
    for edge in (-1,1):
        y=y0+edge*(STAIR_WIDTH/2+.03)
        handrail('Stairs / sloping stainless rails',(start_x,y,base),(start_x+direction*14*run,y,base+14*rise))
        tube('Stairs / structural stringers',(start_x,y,base-.24),(start_x+direction*14*run,y,base+14*rise-.24),.095,DARK,8)
# One intermediate return platform joins both flights at the west end.
box('Stairs / return landing',(-40.88,-29.275,mid-.16),(1.84,4.65,.32),ROOF)
box('Stairs / return landing pavers',(-40.88,-29.275,mid+.016),(1.80,4.60,.03),PAVER)
handrail('Stairs / return west guard',(-41.8,-31.6,mid),(-41.8,-26.95,mid))
handrail('Stairs / return front guard',(-41.8,-31.6,mid),(-39.96,-31.6,mid))
handrail('Stairs / return rear guard',(-41.8,-26.95,mid),(-39.96,-26.95,mid))
for y in (-31.3,-27.3):
    box('Stairs / landing support legs',(-41.45,y,(mid-.32)/2),(.30,.35,mid-.32),METAL)
# Short level threshold immediately after the booth's left door; first riser is next to it.
box('Stairs / ground landing',(-34.7,-30.65,.04),(1.0,1.8,.08),ROOF)


# Ground-level bridge structure and rear transfer hall, from the two new photos.
# Blender coordinates: front yard negative Y; transfer hall extends behind office to +Y.
SHEET=mat('Transfer hall blue-gray corrugated steel',(.46,.61,.68),.52,.35)
RIB=mat('Transfer hall raised seams',(.59,.70,.74),.46,.48)
BASEBLUE=mat('Blue-gray lower wall band',(.13,.25,.30),.8)
ASPHALT=mat('Repaired asphalt patches',(.26,.28,.28),.97)
FENCE=mat('Green galvanized security fencing',(.09,.22,.19),.55,.48)
WIRE=mat('Silver security wire',(.43,.51,.51),.35,.65)

# Office east elevation: narrow corner windows and three-light grouped windows.
def east_window(name,y,z,w,h,panes):
    box(name+' / recess',(34.535,y,z),(.08,w+.18,h+.18),DARK)
    box(name+' / glazing',(34.585,y,z),(.045,w,h),GLASS)
    for fraction in ((0,.24,.76,1) if panes==3 else (0,1)):
        yy=y+w*(fraction-.5)
        box(name+' / blue mullions',(34.65,yy,z),(.13,.075,h+.1),BLUE)
    for dz in (-h/2,h/2,-.20):
        box(name+' / blue transoms',(34.66,y,z+dz),(.14,w+.08,.075),BLUE)
    box(name+' / sill',(34.70,y,z-h/2-.09),(.28,w+.23,.09),METAL)
for z in (6.6,10.05,13.5):
    east_window('RightSide / narrow corner windows',-3.8,z,.95,1.85,1)
    east_window('RightSide / grouped office windows',2.05,z,3.15,1.85,3)
box('RightSide / blue plinth',(34.56,-.8,.47),(.12,10.1,.9),BASEBLUE)
for y in (-4.8,5.3):
    tube('RightSide / service downpipes',(34.73,y,.6),(34.73,y,16.35),.048,METAL,8)
for z in (8.3,11.75):
    box('RightSide / floor joints',(34.57,-.6,z),(.07,10.8,.065),ROOF)
# Photographed blue-green entrance canopy and arched trim.
box('Right / projecting blue entrance canopy',(29.5,-8.62,3.85),(5.35,1.8,.64),CANOPY)
box('Right / canopy silver cap',(29.5,-8.62,4.17),(5.45,1.9,.06),METAL)
text('Right / D portal','D',(29.5,-9.545,3.84),.49,WHITE)
for x in (27.1,31.9):
    for z in (3.65,3.77,3.89,4.01):
        box('Right / canopy fins',(x,-9.54,z),(.56,.08,.045),DARK)
for i in range(24):
    a=math.pi*i/24;b=math.pi*(i+1)/24
    tube('Right / arched entrance pediment',(29.5+1.9*math.cos(a),-8.02,4.17+.75*math.sin(a)),(29.5+1.9*math.cos(b),-8.02,4.17+.75*math.sin(b)),.10,TILE,8)

# Photo 6: the west wall continues the line of the terminal office tower.
# Keep the east wall on the datum used by the photographed canopy and glazing.
hall_east=32
hall_width=hall_east-west_end
hall_center=(west_end+hall_east)/2
box('Warehouse / lower wall base',(hall_center,33,1.42),(hall_width,54,2.84),ROOF)
box('Warehouse / corrugated upper shell',(hall_center,33,8.16),(hall_width,54,10.65),SHEET)
box('Warehouse / blue plinth',(hall_center,33,.54),(hall_width+.15,54.15,1.05),BASEBLUE)
for i in range(154):
    y=6.25+i*.35
    box('Warehouse / east vertical sheet seams',(hall_east+.035,y,8.23),(.075,.032,10.53),RIB)
    box('Warehouse / west vertical sheet seams',(west_end-.035,y,8.23),(.075,.032,10.53),RIB)
panel_count=round(hall_width/.35)
for i in range(panel_count):
    x=west_end+(i+.5)*hall_width/panel_count
    for y in (5.965,60.035):
        box('Warehouse / end wall sheet seams',(x,y,8.23),(.032,.075,10.53),RIB)
# Sloped closure follows the roof all the way to the west edge.
eaves=[(west_end,6,14),(hall_east,6,14),(hall_east,60,13.55),(west_end,60,13.55)]
poly('Warehouse / eave closure',SHEET,[(x,y,13.46) for x,y,z in eaves]+eaves,
     [(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])
poly('Warehouse / low pitch roof',RIB,[(west_end-.25,5.8,14),(hall_east+.25,5.8,14),
    (hall_east+.25,60.2,13.55),(west_end-.25,60.2,13.55)],[(0,1,2,3)])
roof_bays=round(hall_width)
for i in range(roof_bays+1):
    x=west_end+i*hall_width/roof_bays
    tube('Warehouse / roof standing seams',(x,5.8,14.035),(x,60.2,13.585),.022,METAL,5)
for y,z in ((5.8,13.97),(60.2,13.52)):
    box('Warehouse / roof edge fascia',(hall_center,y,z),(hall_width+.5,.22,.25),RIB)
for x in (west_end-.17,hall_east+.17):
    tube('Warehouse / side roof edge',(x,5.8,14.0),(x,60.2,13.55),.09,METAL,8)
# High strip glazing on the photographed east elevation.
box('Warehouse / east clerestory recess',(32.10,31.6,11.25),(.09,43.3,1.76),DARK)
box('Warehouse / east clerestory glazing',(32.165,31.6,11.25),(.045,43.1,1.60),GLASS)
for i in range(41):
    y=10.05+i*1.075
    box('Warehouse / high window mullions',(32.225,y,11.25),(.13,.055,1.72),RIB)
for z in (10.40,11.25,12.10):
    box('Warehouse / high window transoms',(32.23,31.6,z),(.14,43.3,.065),RIB)
for y in (16.0,38.6):
    box('Warehouse / high ventilation openings',(32.24,y,11.25),(.04,2.05,1.58),GLASS_DARK)
    for yy in (y-.75,y-.25,y+.25,y+.75):
        box('Warehouse / vent louvers',(32.28,yy,11.25),(.06,.065,1.55),DARK)
for y in (9,22,35,48,58):
    tube('Warehouse / rainwater pipes',(32.34,y,.5),(32.34,y,13.65),.07,METAL,8)
# Long east-side canopy and conspicuous diagonal wall stays.
box('Warehouse / east service canopy',(33.9,33.5,4.28),(3.8,43,.14),METAL)
box('Warehouse / canopy blue fascia',(35.82,33.5,4.12),(.15,43.2,.3),BLUE)
for y in range(13,55,5):
    tube('Warehouse / diagonal canopy stays',(32.25,y,6.35),(35.6,y,4.42),.055,DARK,8)
for y in (15,28,41,53):
    box('Warehouse / canopy outer columns',(35.55,y,2.08),(.18,.18,4.16),METAL)
for i in range(58):
    box('Warehouse / canopy roof seams',(33.9,12.5+i*.74,4.38),(3.65,.025,.04),ROOF)
# Side SF sign, modeled lettering rather than a guessed photo texture.
badge('Warehouse / side crest',(32.46,40.7,8.35),1.41,INK,True)
text('Warehouse / SF side sign','EXPRESS',(32.45,45.25,8.94),1.4,INK,rotation=(math.pi/2,0,math.pi/2))
text('Warehouse / Chinese side sign','顺 丰 速 运' if FONT else 'TRANSFER HALL',(32.45,45.25,7.66),.95,INK,rotation=(math.pi/2,0,math.pi/2),font=FONT)

# Bridge pier pads and longitudinal beam flanges.
for y in (-10.5,-22.8,-28.8):
    for x in (-34.85,-31.15):
        box('Bridge / pier foundation pads',(x,y,.11),(1.0,1.05,.22),ROOF)
        box('Bridge / pier caps',(x,y,DECK-.41),(.82,.85,.25),ROOF)
for x in (-34.70,-31.30):
    box('Bridge / steel longitudinal beam webs',(x,-18.5,DECK-.56),(.10,20.8,.38),DARK)
    for z in (DECK-.76,DECK-.36):
        box('Bridge / longitudinal beam flanges',(x,-18.5,z),(.28,20.8,.055),METAL)

# Right-side circulation yard: drainage channel, crossing and separated parking bays.
for y in range(-20,60,7):
    box('EastYard / parking stripes',(43.0,y,.016),(7.8,.09,.025),LINE)
box('EastYard / lane edge',(38,-.5,.016),(.09,54,.025),LINE)
box('EastYard / drainage channel',(36.7,20,.015),(.32,80,.028),DARK)
for i in range(190):
    box('EastYard / drain grate bars',(36.7,-19.8+i*.42,.036),(.34,.048,.025),METAL)
for i in range(11):
    box('EastYard / pedestrian crossing',(43,-15+i*.70,.022),(5.0,.30,.026),LINE)
for y in (0,20,40,57):
    box('EastYard / yellow protection blocks',(37.3,y,.42),(.60,1.1,.84),YELLOW)
    box('EastYard / black protection bands',(37.3,y,.45),(.62,1.12,.22),DARK)
# Local pavement repairs visible from the ground; kept low contrast.
for x,y,w,d in ((42,-21,4.2,1.1),(46,-6,3,1.8),(40,46,2.8,2.1)):
    box('EastYard / repaired paving',(x,y,.012),(w,d,.018),ASPHALT)

# East service-yard boundary remains closed; both public gates are on the front.
for ya,yb in ((-20,64),):
    for y in range(ya,yb+1,3):
        tube('Security / east fence posts',(50,y,.05),(50,y,2.65),.055,FENCE,8)
        box('Security / red post caps',(50,y,2.70),(.13,.13,.10),RED)
    for z in (.15,1.3,2.5):tube('Security / east horizontal rails',(50,ya,z),(50,yb,z),.025,FENCE,6)
    for i in range(int((yb-ya)/.22)):
        y=ya+i*.22
        tube('Security / welded mesh uprights',(50,y,.15),(50,y,2.5),.009,FENCE,5)
    for i in range(14):
        z=.18+i*.175
        tube('Security / welded mesh horizontal wires',(50,ya,z),(50,yb,z),.008,FENCE,5)
    for i in range(int((yb-ya)*15)):
        a=i*math.tau/18;b=(i+1)*math.tau/18;y=ya+i/15
        tube('Security / coiled top wire',(50+.34*math.cos(a),y,2.9+.34*math.sin(a)),(50+.34*math.cos(b),y+1/15,2.9+.34*math.sin(b)),.012,WIRE,5)
# Guardrails and warning blocks at the yard entrance, leaving the animated truck lane clear.
for x in (40,49):
    box('Security / entrance yellow blocks',(x,-24,.48),(1.0,.65,.96),YELLOW)
    for z in (.28,.65):
        box('Security / entrance black bands',(x,-24,z),(1.03,.68,.18),DARK)
handrail('Security / low entry guardrail',(40.6,-24,.04),(48.4,-24,.04))


# Small planted containers visible along the service-yard boundary.
LEAF=mat('Service yard shrub foliage',(.18,.31,.13),.95)
for i,y in enumerate((0,9,19,32,45)):
    box('EastYard / concrete planters',(48.3,y,.36),(1.45,2.2,.72),ROOF)
    for j in (-1,1):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2,radius=1,location=(48.3,y+j*.47,1.22))
        shrub=bpy.context.object;shrub.name='EastYard / planted shrub '+str(i)+' '+str(j)
        shrub.scale=(.62,.77,.83);shrub.data.materials.append(materials[LEAF])

# Controlled entrance: stair house, one-way exit and guard booth share the same front line.
BOOTH=mat('Guard booth warm aluminum panels',(.60,.63,.57),.45,.32)
TRIM=mat('Guard booth bronze window frames',(.45,.34,.17),.4,.50)
TEAL=mat('Parking canopy painted steel',(.09,.23,.24),.53,.35)
PANEL=mat('Stair enclosure silver sheet panels',(.53,.65,.68),.5,.38)
PANELJOINT=mat('Stair enclosure panel joints',(.30,.42,.45),.66,.2)
CARBLUE=mat('Visitor car blue-gray paint',(.12,.25,.32),.3,.52)
CARSILVER=mat('Visitor car silver paint',(.54,.61,.61),.29,.60)
GX,GY=-32.0,-31.5
# Shared front line Y=-33.1; front and west doors are genuine openings, not a solid glazing cube.
box('Entrance / guard booth floor',(GX,GY,.07),(4.0,3.2,.14),ROOF)
box('Entrance / shared secure lobby floor',(-38.2,-31.15,.025),(8.5,3.9,.05),ROOF)
for x in (GX-1.98,GX+1.98):
    for y in (GY-1.58,GY+1.58):
        box('Entrance / booth corner posts',(x,y,1.48),(.11,.11,2.90),TRIM)
# East and rear glazed walls.
box('Entrance / guard booth glazing east',(GX+1.96,GY,1.83),(.055,3.08,1.7),GLASS)
box('Entrance / booth east base',(GX+1.96,GY,.55),(.08,3.08,.96),BOOTH)
box('Entrance / guard booth glazing rear',(GX,GY+1.55,1.83),(3.88,.055,1.7),GLASS)
box('Entrance / booth rear base',(GX,GY+1.55,.55),(3.88,.08,.96),BOOTH)
for z in (1.0,2.69):
    box('Entrance / booth east frames',(GX+2,GY,z),(.10,3.2,.075),TRIM)
    box('Entrance / booth rear frames',(GX,GY+1.60,z),(4,.10,.075),TRIM)
# Front door spans X=-33.05..-31.55. Keep floor-to-header opening unobstructed.
for x,w in ((-33.50,.94),(-30.77,1.46)):
    box('Entrance / booth front sidelights',(x,-33.10,1.83),(w,.055,1.7),GLASS)
    box('Entrance / booth front base panels',(x,-33.10,.55),(w,.08,.96),BOOTH)
for x in (-33.05,-31.55):
    box('Entrance / front door jambs',(x,-33.15,1.35),(.075,.10,2.7),TRIM)
box('Entrance / front door lintel',(-32.30,-33.15,2.72),(1.58,.10,.09),TRIM)
# Front leaf open inward, clear the entry line and the west internal door.
box('Entrance / booth front door open leaf',(-33.05,-32.40,1.35),(.055,1.4,2.55),GLASS_DARK)
box('Entrance / front leaf handle',(-32.99,-32.30,1.25),(.055,.27,.04),METAL)
# West wall, interrupted by the internal door Y=-31.25..-30.05.
for y,length in ((-32.18,1.79),(-29.99,.12)):
    box('Entrance / booth west glazing',(-34,y,1.83),(.055,length,1.7),GLASS)
    box('Entrance / booth west base',(-34,y,.55),(.08,length,.96),BOOTH)
for y in (-31.25,-30.05):
    box('Entrance / internal left door jambs',(-34.06,y,1.35),(.10,.075,2.7),TRIM)
box('Entrance / internal left door lintel',(-34.06,-30.65,2.72),(.10,1.28,.09),TRIM)
box('Entrance / internal left door open leaf',(-33.40,-31.25,1.35),(1.2,.055,2.55),GLASS_DARK)
box('Entrance / internal left door handle',(-33.20,-31.19,1.25),(.27,.045,.04),METAL)
box('Entrance / guard desk',(-30.65,-31.8,.86),(.65,1.35,.13),DARK)
box('Entrance / guard booth roof',(GX,GY,2.96),(4.7,3.92,.28),TEAL)
box('Entrance / booth roof cap',(GX,GY,3.13),(4.85,4.07,.06),METAL)
box('Entrance / booth sign backing',(GX,-33.48,2.95),(2.3,.045,.26),WHITE)
text('Entrance / guard booth sign','人员入口' if FONT else 'ENTRY',(GX,-33.52,2.95),.21,DARK,font=FONT)
# Keep the tall street-facing screen, but step the side down towards the yard.
# An open rail above the low return preserves the sight line in bridge photo 2.
box('Entrance / stair enclosure west panels',(-42.43,-29.78,2.65),(.14,6.64,5.30),PANEL)
box('Entrance / stair enclosure rear panels',(-38.83,-26.46,2.18),(7.33,.14,4.36),PANEL)
box('Entrance / stair enclosure front panels',(-39.58,-33.10,3.19),(5.70,.14,6.38),PANEL)
box('Entrance / front panel horizontal joints',(-39.58,-33.10,6.38),(5.8,.23,.09),CHROME)
for z in (1.07,2.14,3.21,4.28,5.35):
    if z<5.3:box('Entrance / west panel horizontal joints',(-42.515,-29.78,z),(.025,6.64,.022),PANELJOINT)
    box('Entrance / front panel horizontal joints',(-39.58,-33.19,z),(5.7,.025,.022),PANELJOINT)
for x in (-42.4,-41,-39.6,-38.2,-36.8):
    box('Entrance / front panel vertical joints',(x,-33.19,3.19),(.022,.025,6.38),PANELJOINT)
for y in (-32.5,-31,-29.5,-28,-26.5):
    box('Entrance / west panel vertical joints',(-42.515,y,2.65),(.025,.022,5.3),PANELJOINT)
# The upper flight looks down into an open stairwell, with low return panels.
for i in range(14):
    x=-39.96+(i+.5)*run
    h=mid+(i+1)*rise
    box('Stairs / return skirt',(x,-26.91,h/2),(run,.095,h),PANEL)
# Exit cage occupies only the middle cell. Behind it, the booth's west door opens to the stairs.
TX,TY=-35.35,-32.7
for x in (-36.55,-34.15):
    box('Entrance / turnstile side partition',(x,TY,1.15),(.08,2.20,2.3),METAL)
# Cut open front and rear of the cage; side grids prevent bypassing the rotor.
for i in range(24):
    a=i*math.tau/24
    if abs(math.cos(a))>.60:
        x=TX+.86*math.cos(a);y=TY+.86*math.sin(a)
        tube('Entrance / one-way turnstile cage',(x,y,.08),(x,y,2.20),.022,METAL,6)
for i in range(32):
    a=i*math.tau/32;b=(i+1)*math.tau/32
    tube('Entrance / turnstile crown',(TX+.89*math.cos(a),TY+.89*math.sin(a),2.23),(TX+.89*math.cos(b),TY+.89*math.sin(b),2.23),.035,METAL,8)
tube('Entrance / one-way exit rotor',(TX,TY,.04),(TX,TY,2.20),.065,METAL,12)
for k in range(3):
    a=k*math.tau/3+.20
    for z in (.30,.62,.94,1.26,1.58,1.90):
        tube('Entrance / rotor radial bars',(TX,TY,z),(TX+.76*math.cos(a),TY+.76*math.sin(a),z),.022,METAL,6)
box('Entrance / exit crown sign',(TX,-33.60,2.35),(2.25,.08,.28),TEAL)
text('Entrance / one-way exit label','单向出口' if FONT else 'EXIT ONLY',(TX,-33.66,2.35),.21,WHITE,font=FONT)
# Rails separate the incoming front door and outgoing turnstile queue.
handrail('Entrance / entry exit queue divider',(-34.10,-33.3,.02),(-34.10,-39.0,.02))
# Painted ladder terminates at the rotor. The route into the booth is separate.
for x in (TX-1,TX+1):
    box('Entrance / pedestrian continuous edges',(x,-47.0,-.004),(.13,27.4,.009),LINE)
for i in range(17):
    box('Entrance / pedestrian ladder rungs',(TX,-60.3+i*1.65,-.003),(2,.105,.009),LINE)
for y in (-49,-40):
    x=TX-1.85
    box('Entrance / exit outward arrow',(x,y,-.003),(.14,1.35,.009),LINE)
    poly('Entrance / exit outward arrow',LINE,[(x-.35,y-.55,.002),(x+.35,y-.55,.002),(x,y-1.28,.002)],[(0,2,1)])
# Vehicle-only transverse lane under the bridge, between the relocated pier rows.
box('Circulation / underbridge asphalt surface',(-38.5,-16.2,.035),(29,7.6,.026),ASPHALT)
for y in (-12.4,-20.0):
    box('Circulation / underbridge road edges',(-32,y,.069),(42,.14,.028),LINE)
for x in (-50,-40,-30):
    box('Circulation / eastbound underbridge arrows',(x,-16.2,.070),(2.2,.18,.028),LINE)
    poly('Circulation / eastbound underbridge arrows',LINE,[(x+.65,-16.85,.087),(x+.65,-15.55,.087),(x+1.55,-16.2,.087)],[(0,1,2)])
# Retain the separate car approach to the office, right of the pedestrian facilities.
for x in (-20.0,-13.4):
    box('Entrance / vehicle lane edges',(x,-45,.021),(.14,32,.028),LINE)
for y in (-56,-43):
    box('Entrance / forward vehicle arrows',(-16.7,y,.026),(.20,2.4,.03),LINE)
    poly('Entrance / forward vehicle arrows',LINE,[(-17.4,y+.65,.043),(-16,y+.65,.043),(-16.7,y+1.60,.043)],[(0,1,2)])
handrail('Entrance / pedestrian roadside separation',(-29.8,-51,.02),(-29.8,-33.1,.02))
# Short blue-white mesh return directly beside the booth.
for a,b,colour in ((-30,-25,BLUE),(-25,-20.3,WHITE),(-13,-4,WHITE)):
    for layer in range(1,12):
        z=.15+layer*.17
        tube('Entrance / mesh weave',(a,-33,z),(b,-33,z),.011,colour,5)
    for x in (a,b):box('Entrance / mesh fence posts',(x,-33,1.13),(.10,.10,2.26),colour)
    for z in (.15,2.2):tube('Entrance / mesh fence horizontal rails',(a,-33,z),(b,-33,z),.025,colour,6)
    for i in range(math.ceil((b-a)/.2)+1):
        x=a+(b-a)*i/math.ceil((b-a)/.2)
        tube('Entrance / mesh fence wires',(x,-33,.15),(x,-33,2.2),.012,colour,5)
for y in (-33,-37.2):box('Entrance / open gate frame',(-20.3,y,1.12),(.10,.10,2.24),BLUE)
for z in (.16,2.15):tube('Entrance / open gate rails',(-20.3,-33,z),(-20.3,-37.2,z),.026,BLUE,6)
for i in range(22):
    y=-33-i*.2;tube('Entrance / open gate mesh',(-20.3,y,.16),(-20.3,y,2.15),.012,BLUE,5)
box('Entrance / barrier operator',(-20.57,-31.3,.60),(.45,.46,1.2),BOOTH)
box('Entrance / raised barrier arm',(-20.57,-31.3,2.83),(.10,.10,3.50),WHITE)
for z in (1.35,2.05,2.75,3.45,4.15):box('Entrance / barrier red stripes',(-20.57,-31.3,z),(.115,.115,.23),RED)

# Steel parking canopies on both sides of the approach.
def parking_canopy(name,x0,x1,y0,y1):
    roof=[(x0,y0,3.45),(x1,y0,3.13),(x1,y1,3.13),(x0,y1,3.45)]
    poly(name+' / roof',TEAL,roof,[(0,1,2,3)])
    for x,z in ((x0,3.45),(x1,3.13)):
        box(name+' / longitudinal eaves',(x,(y0+y1)/2,z),(.13,y1-y0+.2,.18),TEAL)
        for y in (y0+.2,y0+7,y0+14,y0+21,y1-.2):
            box(name+' / steel columns',(x,y,z/2),(.13,.13,z),TEAL)
            tube(name+' / column knee braces',(x,y,z-.65),(x+(1 if x==x0 else -1)*.7,y,z-.05),.035,TEAL,6)
    for i in range(math.ceil((y1-y0)/.65)+1):
        y=y0+i*.65
        tube(name+' / corrugated roof seams',(x0,y,3.47),(x1,y,3.15),.018,METAL,5)
    for y in range(int(y0)+1,int(y1),4):
        box(name+' / parking bay stripes',((x0+x1)/2,y,.022),(x1-x0-.4,.08,.028),LINE)
parking_canopy('Entrance / west parking canopy',-49.4,-41.8,-59,-34.2)
parking_canopy('Entrance / east parking canopy',-28.5,-21.5,-59,-36.5)

# Simple passenger cars for the photographed parking rows; no people/registration details.
def visitor_car(name,x,y,paint,angle=math.pi/2):
    def p(a,b,c):return (x+a*math.cos(angle)-b*math.sin(angle),y+a*math.sin(angle)+b*math.cos(angle),c)
    def cb(part,c,size,material):box(name+' / '+part,p(*c),size,material,angle)
    # A tapered shell with rounded bumpers, two different greenhouse profiles,
    # inset wheel faces and continuous glazing on all four sides.
    suv=(round(x*10)+round(y))%3!=0
    rings=[]
    for z,w,d,r in [(.27,.79,2.08,.19),(.39,.89,2.21,.24),(.68,.935,2.24,.23),(.87,.929,2.20,.21),(.98,.851,2.1,.20),(1.04,.816,1.94,.18)]:
        rings.append([p(u,v,z) for u,v in round_outline(-w,w,-d,d,r)])
    n=len(rings[0])
    for i in range(len(rings)-1):
        poly(name+' / bodyshell',paint if i else TYRE,rings[i]+rings[i+1],[(k,(k+1)%n,n+(k+1)%n,n+k) for k in range(n)])
    poly(name+' / bonnet',paint,rings[-1],[tuple(range(n))])
    top=1.69 if suv else 1.49
    rear=1.9 if suv else 1.43
    rear_top=1.57 if suv else .76
    bottom=[p(u,v,1.01) for u,v in [(-.84,-1.32),(.84,-1.32),(.84,rear),(-.84,rear)]]
    roof=[p(u,v,top) for u,v in [(-.707,-.54),(.707,-.54),(.707,rear_top),(-.707,rear_top)]]
    poly(name+' / panoramic glass',GLASS_DARK,bottom+roof,[(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])
    for j in range(4):
        tube(name+' / pillars',bottom[j],roof[j],.043 if j<2 else .077,paint)
        tube(name+' / brightwork',bottom[j],bottom[(j+1)%4],.021,CHROME)
    cb('roof',(0,(rear_top-.54)/2,top), (1.45,rear_top+.6,.08),paint)
    for side in (-1,1):
        cb('tail lamps',(side*.60,2.203,.817),(.47,.048,.13),PAINT)
        cb('mirrors',(side*.932,-.91,1.117),(.225,.165,.116),paint)
        for b in ([.16,1.09] if suv else [.13]):
            tube(name+' / pillars',p(side*.85,b,1),p(side*.717,b,top),.043,INK)
        if suv:tube(name+' / roof rails',p(side*.62,-.38,top+.068),p(side*.62,1.44,top+.068),.028,METAL)
        for b in (-.06,.964):
            cb('handles',(side*.934,b,.873),(.022,.21,.03),METAL)
        for by in (-1.37,1.39):
            tube(name+' / tyres',p(side*.773,by,.35),p(side*.98,by,.35),.36,TYRE,20)
            tube(name+' / rims',p(side*.982,by,.35),p(side*.99,by,.35),.225,RIM,16)
            tube(name+' / hubs',p(side*.99,by,.35),p(side*.994,by,.35),.196,DARK,16)
            for k in range(7):
                a=k*math.tau/7
                tube(name+' / spokes',p(side*.996,by,.35),p(side*.996,by+.2*math.sin(a),.35+.2*math.cos(a)),.022,METAL,5)
    cb('front grille',(0,-2.226,.68),(1.22,.036,.24),INK)
    for h in (.61,.68,.75):cb('grille bars',(0,-2.25,h),(1.17,.014,.015),METAL)
    for xx in (-.61,.61):cb('headlamps',(xx,-2.194,.825),(.42,.056,.12),WHITE)
    cb('rear trim',(0,2.218,.78),(1.5,.026,.05),METAL)
    cb('rear plate',(0,2.246,.61),(.44,.022,.14),BLUE)
for i,(y,paint) in enumerate(((-56,CARBLUE),(-52,CARSILVER),(-48,WHITE),(-44,CARBLUE),(-40,WHITE),(-36.5,BLACK))):
    visitor_car('Entrance / west parked car '+str(i+1),-44.65,y,paint)
for i,y in enumerate((-55,-47,-39)):
    visitor_car('Entrance / east parked car '+str(i+1),-25.8,y,WHITE if i!=1 else BLACK,angle=-math.pi/2)


# Two front roadside gates: construct in reusable local frontage coordinates,
# then rotate the entire assembly to face the office facade (negative Y).
# Gate spacing and road setback remain provisional.
def asphalt(x,y):
    n=random.randint(-25,25)+int(3*math.sin(x*.06+y*.04))
    return (112+n,116+n,119+n)
png(ROOT/'asphalt.png',512,512,asphalt)
ROAD=mat('Roadside asphalt',(.19,.205,.21),.96,texture='asphalt.png')
CURB=mat('Roadside pale kerb',(.64,.65,.61),.9)
BARK=mat('Roadside tree bark',(.22,.16,.10),.95)
FOLIAGE=[mat('Roadside foliage '+str(i),c,.95) for i,c in enumerate(((.10,.23,.034),(.26,.38,.047),(.06,.19,.03)))]
# Local frontage coordinates before rotation. Ends cover both flanking lanes.
box('Roadside / shared external road',(69,-19,-.13),(16,228,.24),ROAD)
box('Roadside / campus verge',(57.5,-19,-.14),(7,228,.3),GROUND)
for y in range(-131,95,7):
    box('Roadside / yellow center dashes',(69,y,-.004),(.14,3.6,.01),YELLOW)
    for x in (65,73):
        box('Roadside / lane dashes',(x,y,.012),(.10,3,.025),LINE)
for x in (61.3,76.7):box('Roadside / continuous edge lines',(x,-19,.012),(.13,228,.025),LINE)

def roadside_gate(number,cy):
    n='Gate'+str(number)
    def pos(u,v,z):return (54-v,cy+u,z)
    def gb(part,u,v,z,w,d,h,material):box(n+' / '+part,pos(u,v,z),(d,w,h),material)
    def gt(part,a,b,r,material):tube(n+' / '+part,pos(*a),pos(*b),r,material,8)
    def caption(part,body,u,v,z,size,material=WHITE):text(n+' / '+part,body,pos(u,v,z),size,material,(math.pi/2,0,math.pi/2),FONT)
    # Walls are outside the two clear access channels, not across the drive.
    for u in ((-11,11) if number==1 else (11,)):
        w=7
        gb('monument wall',u,0,1.5,w,.65,3,TILE)
        gb('wall coping',u,0,3.03,w+.12,.77,.12,WHITE)
        gb('SF sign panel',u,-.35,1.8,4.65,.08,1.26,INK)
        caption('SF wall lettering','EXPRESS',u+.5,-.405,2,.53)
        caption('Chinese wall lettering','顺 丰 速 运' if FONT else 'SF EXPRESS',u+.5,-.41,1.53,.35)
        if number==1:
            for k,char in enumerate('入口' if u>0 else '访客入口'):
                caption('wall label',char if FONT else '-',7.93*(1 if u>0 else -1),-.405,2.70-.33*k,.29,PAINT)
    # Zebra crossing across each apron, just before the shared roadside.
    for i in range(18):gb('zebra crossing',-7.3+i*.85,-4.6,.022,.42,3.2,.026,LINE)
    gb('stop line',4,-1.8,.022,5.8,.18,.026,LINE)
    for u,direction in (((4,1),(-4,-1)) if number==1 else ((4,-1),)):
        gb('lane arrow stem',u,4,.025,.15,1.8,.03,LINE)
        poly(n+' / lane arrow head',LINE,[pos(u-.55,4+direction*.5,.043),pos(u+.55,4+direction*.5,.043),pos(u,4+direction*1.5,.043)],[(0,1,2)])
    # Upright barrier arm leaves photographed access usable in this static model.
    gb('barrier cabinet',1.96,1,.62,.48,.5,1.24,PAINT)
    gt('raised barrier arm',(1.96,1,1.1),(1.96,1,5.4),.055,WHITE)
    for z in (1.7,2.6,3.5,4.4,5.2):gb('arm red band',1.96,1,z,.13,.13,.28,RED)
    for u in (-6.7,6.7):
        gb('yellow bollard',u,-.5,.46,.34,.34,.92,YELLOW)
        gb('bollard black stripe',u,-.5,.55,.36,.36,.22,DARK)
    # Gate camera and low pedestrian railings.
    gt('CCTV pole',(6.9,1.2,0),(6.9,1.2,5.7),.065,METAL)
    gt('CCTV crossarm',(6.9,1.2,5.6),(5.9,1.2,5.6),.04,METAL)
    gb('CCTV housing',5.9,1.15,5.55,.25,.55,.21,WHITE)
    for start,end in (((6,7.2),) if number==1 else ((-14.4,-1.5),(6,7.2))):
        for z in (.25,1.05):gt('pedestrian rail',(start,-2,z),(end,-2,z),.035,WHITE)
        for i in range(int((end-start)/.27)+1):
            u=start+i*.27;gt('pedestrian uprights',(u,-2,.1),(u,-2,1.05),.02,WHITE)
    if number==1:
        # Rounded silver kiosk with continuous front glazing and black SF fascia.
        outline=round_outline(51.6,55.1,cy-1.65,cy+1.65,.65)
        prism(n+' / rounded kiosk base',outline,.08,1.05,BOOTH)
        prism(n+' / rounded kiosk glazing',outline,1.05,2.75,GLASS)
        prism(n+' / curved black fascia',outline,2.75,3.6,DARK)
        prism(n+' / silver roof cap',outline,3.60,3.70,METAL)
        for u in (-1.1,0,1.1):gt('kiosk window mullions',(u,-1.13,1.0),(u,-1.13,2.75),.035,METAL)
        gb('red fascia band',0,-1.14,2.86,2.25,.04,.06,RED)
        caption('kiosk label','保安值班' if FONT else 'SECURITY',0,-1.17,1.48,.22)
    else:
        # Red duty booth and adjacent broad branded entrance wall.
        gb('red duty booth',-4,1.3,1.22,2.7,2.4,2.44,PAINT)
        gb('duty booth front glazing',-4,.075,1.56,2.35,.06,1.2,GLASS)
        gb('duty booth side glazing',-2.62,1.3,1.56,.06,2,1.2,GLASS)
        gb('duty booth roof',-4,1.3,2.52,3.05,2.75,.18,DARK)
        for u in (-5.2,-4,-2.8):gb('booth mullion',u,.02,1.55,.06,.07,1.3,METAL)
        # Faceted peaked canopy matching the photo silhouette.
        poly(n+' / peaked canopy',DARK,[pos(-5.55,-.15,2.65),pos(-2.45,-.15,2.65),pos(-2.45,2.75,2.65),pos(-5.55,2.75,2.65),pos(-4,1.3,3.45)],[(0,1,4),(1,2,4),(2,3,4),(3,0,4)])
        gb('large SF entrance wall',-10,1.15,1.80,8.9,2.3,3.6,TILE)
        gb('black entrance fascia',-9.4,1.1,3.68,10,2.5,.98,INK)
        gb('fascia red line',-9.4,-.17,3.34,9.97,.04,.07,PAINT)
        caption('large SF badge','EXPRESS',-9.15,-.03,2.36,1.03,INK)
        caption('large Chinese badge','顺 丰 速 运' if FONT else 'SF EXPRESS',-9.15,-.03,1.42,.69,INK)
        caption('fascia slogan','寄快递 找顺丰' if FONT else 'SF EXPRESS',-9.0,-.18,3.78,.54)
        for k,char in enumerate('出口' if FONT else 'EXIT'):
            caption('exit wall label',char,8,-.40,2.64-k*.46,.44,PAINT)
        gb('hours panel',-5.3,-.18,3.77,.94,.05,.71,WHITE)
        caption('hours','24',-5.3,-.22,3.77,.56,INK)
    return n

west,east=[cx+25 for cx in GATES]
roadside_gate(1,west)
roadside_gate(2,east)
for ya,yb in ((-133,west-14.5),(west+14.5,east-14.5),(east+14.5,95)):
    box('Roadside / boundary low wall',(54,(ya+yb)/2,.35),(.32,yb-ya,.7),TILE)
    for y in range(math.ceil(ya),math.floor(yb)+1,3):tube('Roadside / boundary posts',(54,y,.6),(54,y,2.5),.045,FENCE)
    for z in (.8,2.4):tube('Roadside / boundary rails',(54,ya,z),(54,yb,z),.026,FENCE)
    for i in range(int((yb-ya)/.3)):
        y=ya+i*.3;tube('Roadside / boundary mesh',(54,y,.7),(54,y,2.4),.012,FENCE,5)
# Front frontage placement: local (x,y) -> world (y-25,-12-x).
# Both gates now face the SAME side as the main office elevation.
front_transform=Matrix(((0,1,0,-25),(-1,0,0,-12),(0,0,1,0),(0,0,0,1)))
for (name,material),(verts,faces) in geometry.items():
    if name.startswith(('Gate1 /','Gate2 /','Roadside /')):
        verts[:]=[(y-25,-12-x,z) for x,y,z in verts]
bpy.context.view_layer.update()  # Resolve newly created text transforms before rotating to street coordinates.
for obj in list(bpy.context.scene.objects):
    if obj.name.startswith(('Gate1 /','Gate2 /','Roadside /')):
        obj.matrix_world=front_transform @ obj.matrix_world
# A single front slab meets the foundation at Y=-29.5 everywhere.
box('FrontAccess / continuous forecourt',(-44,-47.75,-.22),(228,36.5,.42),GROUND)
for num,cx in enumerate(GATES,1):
    for dx in ((-11,11) if num==1 else (11,)):
        badge('Gate wall crest',(cx+dx-1.11,-66.44,1.81),.50,WHITE)
badge('Kiosk crest',(GATES[0],-67.2,3.22),.33,WHITE)
badge('Delivery fascia crest',(GATES[1]-11.85,-66.22,3.75),.32,WHITE)
badge('Large delivery crest',(GATES[1]-12.15,-66.15,1.93),1.02,INK)
# Forecourt division at the end of the transverse lane. The truck travels at Y=-24.
for x in range(-4,36,2):
    box('Yard / short white separators',(x,-27.45,.012),(.86,.17,.025),LINE)
# An opaque freestanding screen interrupts this fence. From the loading yard
# the struts are visible, from the street the lettering faces the right gate.
for x0,x1 in ((-4,31),(43,50)):
    for x in range(x0,x1,3):
        tube('Yard / braced fence posts',(x,-31,0),(x,-31,2.65),.055,FENCE)
        box('Yard / painted caps',(x,-31,2.7),(.13,.13,.12),PAINT)
    for i in range(math.ceil((x1-x0)/.13)):
        x=x0+i*.13
        tube('Yard / screen mesh',(x,-31,.08),(x,-31,2.6),.012,FENCE,5)
    for i in range(17):
        z=.10+i*.155
        tube('Yard / screen horizontals',(x0,-31,z),(x1,-31,z),.013,FENCE,5)
for x in (34,19,2):
    box('Yard / road dividers',(x,-29.7,.39),(1.4,.56,.78),YELLOW)
handrail('Yard / low divider',(8,-30.8,0),(8,-28.2,0))
# Placard represented by its layout only; body copy is not legible.
box('EastYard / framed placard',(50.09,10,1.62),(.10,2.35,1.24),INK)
box('EastYard / notice board',(50.16,10,1.62),(.045,2.27,1.16),WHITE)
for i in range(7):
    box('EastYard / notice rules',(50.19,10,2.03-.133*i),(.012,1.28 if not i else 2.03,.04 if not i else .014),DARK)
for y in (5.5,14,24,36):
    vehicle('EastYard / docked box truck',42.6,y,'truck',math.pi/2)
# Recessed dark weather seals, pendant lamps and reflective tabs on both runs.
for offset in (0,-64.5):
    for i in range(12):
        cx=-25.3+offset+i*4.42
        for dx in (-1.84,1.84):
            box('Docks / flexible jambs',(cx+dx,-5.92,2.39),(.22,.26,3.53),INK)
            for z in (1.2,2.05,2.9,3.75):
                box('Docks / red tabs',(cx+dx,-6.065,z),(.09,.025,.23),PAINT)
                box('Docks / white tabs',(cx+dx,-6.065,z+.16),(.09,.025,.09),WHITE)
        box('Docks / header',(cx,-5.92,4.04),(3.9,.26,.28),INK)
        tube('Docks / suspended lead',(cx-1.47,-7.7,4.48),(cx-1.47,-7.7,3.37),.024,METAL)
        tube('Docks / pendant',(cx-1.47,-7.6,3.33),(cx-1.47,-7.81,3.33),.115,INK,10)
        tube('Docks / diffuser',(cx-1.47,-7.81,3.33),(cx-1.47,-7.82,3.33),.087,WHITE,10)
        for d in range(4):
            box('Docks / parking ticks',(cx-2.21,-10.4-d*2.1,.002),(.095,1.18,.015),LINE)
for x in (-75,-66,-110):
    vehicle('West / parked van',x,-10.4)
# Paint along the side access lanes.
for x in (-141,-133,52):
    for y in range(-58,-27,6):
        box('Roadside / lane guides',(x,y,.017),(.1,3,.018),LINE)
tube('Roadside / green court rail',(-145,-63,3.2),(-145,-1,3.2),.035,FENCE)
for y in range(-63,0,3):
    tube('Roadside / green court uprights',(-145,y,0),(-145,y,4.2),.06,FENCE)
    box('Roadside / court blocks',(-144.5,y,.32),(.30,.32,.64),YELLOW)
for i in range(27):
    z=.14+i*.155
    tube('Roadside / green mesh',(-145,-63,z),(-145,0,z),.014,FENCE,5)
for i in range(315):
    y=-63+i*.2
    tube('Roadside / green mesh',(-145,y,.14),(-145,y,4.18),.012,FENCE,5)
# Painted tubular street barrier visible near the exit, with an open gap at the crossing.
for x0,x1 in ((12,36),(59,69)):
    for i in range((x1-x0)*2):
        x=x0+i*.5
        pts=[(x,-88,.02)]+[(x+.25-.24*math.cos(j*math.pi/8),-88,.84+.24*math.sin(j*math.pi/8)) for j in range(9)]+[(x+.5,-88,.02)]
        for a,b in zip(pts,pts[1:]):tube('Roadside / loop barriers',a,b,.023,WHITE,6)
    tube('Roadside / barrier rail',(x0,-88,.23),(x1,-88,.23),.05,WHITE)
# Clustered deciduous crowns and hanging willow sprays, batched per material.
def tree(x,y,h,willow=False,autumn=False):
    trunk=(x,y,h*.53)
    tube('Planting / trunk',(x,y,0),trunk,h*.019,BARK,9)
    rng=random.Random(int(x*320+y))
    for j in range(17 if willow else 12):
        a=j*2.4
        reach=h*rng.uniform(.08,.26)
        cx,cy=x+reach*math.cos(a),y+reach*math.sin(a)
        top=h*rng.uniform(.65,.98)
        tube('Planting / boughs',(x,y,h*.37),(cx,cy,top),h*.006,BARK,6)
        for k in range(9):
            u=cx+rng.uniform(-.1,.1)*h
            v=cy+rng.uniform(-.1,.1)*h
            w=top+rng.uniform(-.09,.09)*h
            r=h*rng.uniform(.06,.115)
            shade=(GOLD if autumn else FOLIAGE)[rng.randrange(3)]
            verts=[(u,v,w+r)]
            for layer in (1,2):
                for q in range(7):
                    ang=q*math.tau/7
                    d=r*rng.uniform(.65,1.12)
                    verts.append((u+d*math.cos(ang),v+d*math.sin(ang),w+r*(1.55-layer)))
            verts.append((u,v,w-r*(rng.uniform(1.5,3.1) if willow else 1.2)))
            faces=[]
            for q in range(7):
                b,c=q+1,(q+1)%7+1
                faces.extend([(0,b,c),(b,b+7,c+7,c),(15,c+7,b+7)])
            poly('Planting / foliage',shade,verts,faces)
        if willow:
            for k in range(32):
                u=cx+rng.uniform(-1,1)
                v=cy+rng.uniform(-1,1)
                tube('Planting / trailing leaves',(cx,cy,top),(u,v,top-h*rng.uniform(.32,.60)),.055,FOLIAGE[k%3],5)
GOLD=[mat('Autumn leaf '+str(i),c) for i,c in enumerate(((.56,.35,.035),(.36,.31,.05),(.72,.55,.05)))]
for x,y,h in [(-149,-59,10),(-125,-48,8),(-116,-54,10),(-105,-44,8),(-108,-60,7),(46,1,4.6),(47,30,5),(66,-52,9)]:
    tree(x,y,h,autumn=x<0)
tree(55.8,-56,12.2,willow=True)
tree(60,-52,10,willow=True)
for x in (-152,-79,2,65):
    tube('Roadside / utility poles',(x,-69,0),(x,-69,10),.12,METAL)
    tube('Roadside / crossarms',(x,-70,9.5),(x,-68,9.5),.05,METAL)
for x1,x2 in ((-152,-79),(-79,2),(2,65)):
    for i in range(3):
        def span(t):
            return (x1+(x2-x1)*t,-69.9+i*.8,9.5-(4+i*.5)*t*(1-t))
        for j in range(24):tube('Roadside / overhead lines',span(j/24),span((j+1)/24),.024 if i else .044,INK,6)
# The back in photo 4 and the sign visible through gate 2 are one assembly.
def welcome_screen():
    def perforation(x,y):
        v=55 if ((x+4*(y//8%2))%8-4)**2+(y%8-4)**2<=2 else 187
        return v,v+7,v+12
    png(ROOT/'perforated.png',256,256,perforation)
    panel=mat('Punched aluminium',(.5,.55,.6),.52,.26,'perforated.png')
    for i in range(9):
        box('Welcome / perforated panels',(31+(i+.5)*4/3,-31,2.02),(1.326,.14,3.76),panel)
    for i in range(120):
        box('Welcome / rear ribs',(31.05+.1*i,-30.91,2.02),(.04,.065,3.76),METAL)
    for x in (31,35,39,43):
        box('Welcome / rear columns',(x,-30.82,1.97),(.13,.18,3.96),FENCE)
        tube('Welcome / rear braces',(x,-29.25,.04),(x,-30.83,3.86),.071,METAL)
        box('Welcome / anchor pads',(x,-29.25,.025),(.32,.36,.055),DARK)
        tube('Welcome / cap lamps',(x,-30.84,3.94),(x,-30.84,4.09),.075,RED,12)
    for z in (.14,3.91):box('Welcome / rails',(37,-31,z),(12.1,.19,.072),DARK)
    badge('Welcome / emblem',(32.22,-31.19,2.78),1.09)
    for row,z,size,pitch in [('北京航空转运枢纽',2.89,.62,.77),('欢迎您',1.98,.83,1.38)]:
        for i,ch in enumerate(row):
            letter=text('Welcome / raised type',ch,(37+(i-(len(row)-1)/2)*pitch,-31.14,z),size,INK,font=FONT)
            letter.data.extrude=.055
            letter.data.offset=.012
    # Extruded silhouettes in the vertical plane, measured relative to the sign.
    def relief(points,m,d=.13):
        n=len(points)
        if sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1]))<0:points=points[::-1]
        poly('Welcome / relief',m,[(x,-31-y,z) for y in (.075,d) for x,z in points],
             [tuple(reversed(range(n))),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)])
    def bar(x,z,w,h,m,d=.15):box('Welcome / inlay',(x,-31-d,z),(w,.046,h),m)
    tube('Welcome / sun',(42,-31.08,1.67),(42,-31.13,1.67),.51,PAINT,40)
    bar(41.08,.62,3.6,.68,INK)
    for i in range(8):bar(39.37+i*.49,.62,.057,.65,PAINT,.19)
    bar(41.06,1.19,2.89,.36,INK)
    for i in range(16):bar(39.72+i*.18,1.17,.081,.065,METAL,.18)
    for z,w in ((.92,1.93),(1.29,1.58)):
        relief([(41.06+x*w,z+h) for x,h in [(-1,.17),(-.9,.13),(-.76,.16),(-.69,.26),(.69,.26),(.76,.16),(.9,.13),(1,.17),(.94,.035),(-.94,.035)]],ORANGE,.23)
    bar(41,.345,3.87,.17,WHITE,.22)
    bar(36.74,.35,4.64,.13,FOLIAGE[2])
    bar(36.7,.62,3.44,.13,INK)
    bar(36.7,.73,3.45,.06,PAINT)
    for i in range(16):bar(35.12+.21*i,.625,.14,.079,METAL,.18)
    for i in range(5):bar(35.14+.68*i,.87,.28,.22,ORANGE)
    for i in range(3):
        x=35.34+.92*i
        for a,b in [((x,.71),(x,1.19)),((x,1.19),(x+.33,1.19)),((x+.33,1.19),(x+.33,1.04))]:
            tube('Welcome / sorter arms',(a[0],-31.2,a[1]),(b[0],-31.2,b[1]),.04,METAL)
    for i,m in enumerate([PAINT,ORANGE,YELLOW]):
        relief([(33.25+i*.38+x,.8+z) for x,z in [(0,0),(.24,.32),(.42,.32),(.2,0),(.42,-.32),(.24,-.32)]],m)
    bar(32.15,.54,2,.09,ORANGE)
    # Aircraft with swept wings, engine nacelles and a two-tone livery.
    relief([(41.2,3.06),(42.65,3.61),(42.87,3.6),(41.91,3),(42.41,3.23),(42.28,2.64),(41.56,2.71),(40.32,2.44),(40.88,2.92)],BLUE)
    relief([(40.25,3.37),(40.44,3.46),(40.72,3.4),(41.94,2.92),(42.48,2.82),(42.21,2.66),(41.37,2.78),(40.54,3.12)],WHITE,.17)
    relief([(40.29,3.32),(41.55,2.94),(42.33,2.81),(42.23,2.68),(41.42,2.8),(40.56,3.11)],INK,.19)
    relief([(40.57,3.15),(41.61,2.88),(42.34,2.79),(41.45,2.83)],PAINT,.205)
    for x,z in [(40.68,2.73),(41.55,3.08)]:
        tube('Welcome / turbines',(x,-31.16,z),(x,-31.25,z),.105,INK,12)
    text('Welcome / aircraft tail','SF',(42.19,-31.18,3.02),.165,WHITE)
welcome_screen()
# Inside edge of the street fence. Keep the path clear around the back of the kiosk.
def pedestrian_rail(x,y,dx,dy):
    count=round(math.hypot(dx,dy)/2.6)
    def at(t,z):return x+t*dx,y+t*dy,z
    for z in (.13,1.04):tube('Walk / handrails',at(0,z),at(1,z),.032,WHITE)
    for i in range(count+1):
        t=i/count
        box('Walk / posts',at(t,.56),(.094,.094,1.12),WHITE)
        box('Walk / caps',at(t,1.13),(.122,.122,.056),WHITE)
        box('Walk / reflectors',at(t,.88),(.104,.104,.11),ORANGE)
        if i==count:break
        for j in range(1,14):
            u=(i+j/14)/count
            for bottom,top,m in [(.12,.4,BLUE),(.4,1.04,WHITE)]:
                box('Walk / pickets',at(u,(bottom+top)/2),(.028,.028,top-bottom),m)
pedestrian_rail(-33,-62.38,63,0)
pedestrian_rail(30,-62.38,0,5.8)
pedestrian_rail(-12,-33,18,0)
for x in range(-39,34,4):
    box('Walk / stone piers',(x,-66,1.34),(.47,.46,2.68),TILE)
    box('Walk / stone caps',(x,-66,2.69),(.55,.55,.115),CURB)
    for i in range(8):box('Walk / stone joints',(x,-65.766,.3*i+.21),(.466,.012,.018),ROOF)
box('Walk / planted margin',(-2,-65.48,.015),(70,.69,.06),BARK)
box('Walk / outside curb',(-2,-65.09,.048),(70,.12,.12),CURB)
box('Walk / white edge line',(-2,-64.8,.005),(70,.115,.012),LINE)
for x in (-28,-11,7,25):
    tube('Walk / poles',(x,-62.08,0),(x,-62.08,7.15),.114,METAL,12)
    if x==25:continue
    for i in range(12):
        def wire(t):return (x+18*t if x!=-28 else x+17*t,-62.08,6.9-1.8*t*(1-t))
        tube('Walk / overhead cable',wire(i/12),wire((i+1)/12),.021,INK,5)

def pipe_guard(x,y,count):
    for i in range(count+1):
        u=x+i*2.5
        box('Walk / concrete feet',(u,y,.11),(.47,.46,.22),CURB)
        box('Walk / end posts',(u,y,.46),(.19,.21,.66),DARK)
        for z in (.35,.63):box('Walk / reflective bands',(u,y,z),(.20,.22,.094),YELLOW)
    for z in (.28,.705):tube('Walk / crash rails',(x,y,z),(x+count*2.5,y,z),.065,METAL,12)
pipe_guard(-15,-61.67,8)
pipe_guard(29.15,-55,2)
for i in range(12):
    box('Parking / crossing',(37.6,-39-i*.83,.004),(9.7,.41,.015),LINE)
for x,y in [(32,-35),(35,-35),(39,-35),(42,-35),(35.5,-55),(43,-49)]:
    box('Parking / cone base',(x,y,.041),(.48,.48,.092),TYRE)
    prism('Parking / cones',[(x+u,y+v) for u,v in [(-.16,-.16),(.16,-.16),(.16,.16),(-.16,.16)]],.09,.14,TYRE)
    poly('Parking / cones',TYRE,[(x+u*r,y+v*r,h) for r,h in [(.165,.12),(.029,.83)] for u,v in [(-1,-1),(1,-1),(1,1),(-1,1)]],[(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7),(4,5,6,7)])

# Open, roofless steel bays in the two rows east of the lawn.
BAY=mat('Turquoise bay markings',(.01,.39,.38))
for row,cy in enumerate((-42,-58.95)):
    for i in range(11):
        x=6+i*2.6
        box('Parking / bay stripes',(x,cy,.005),(.07,5.55,.014),BAY if row else LINE)
        if i%2==0:
            for y in (cy-2.72,cy+2.72):
                box('Parking / steel columns',(x,y,1.68),(.093,.093,3.36),DARK)
                tube('Parking / kick braces',(x,y+(.68 if y<cy else -.68),.02),(x,y,1.94),.042,METAL)
            box('Parking / transverse beams',(x,cy,3.35),(.11,5.53,.11),DARK)
        if i==10 or (row and i==9) or (i==3 and not row):continue
        visitor_car('Parking / commuter',x+1.3,cy+.14*math.sin(i*2),[BLACK,WHITE,CARBLUE,CARSILVER,BLACK,WHITE,PAINT][(i*3+row)%7],0 if row or i%3==1 else math.pi)
    for y in (cy-2.72,cy+2.72):
        box('Parking / lintels',(19,y,3.32),(26,.09,.11),DARK)
visitor_car('Parking / end car',31.68,-52.4,WHITE,math.pi)
# Kerbed winter planting island. Independent seed keeps other textures stable.
rng=random.Random(194)
def lawn_pixel(x,y):
    n=rng.randint(-31,31)+int(8*math.sin(.14*x+.1*y))
    return 148+n,123+n,85+n
png(ROOT/'winter-grass.png',256,256,lawn_pixel)
GRASS=mat('Dormant grass',(.32,.22,.08),.99,texture='winter-grass.png')
SNOW=mat('Snow remnants',(.80,.89,.93),.97)
prism('Garden / planting bed',round_outline(-12,5.6,-55,-33.5,.57),-.01,.105,GRASS)
for x in (-12,5.6):box('Garden / kerb',(x,-44.25,.082),(.16,21.45,.17),CURB)
for y in (-55,-33.5):box('Garden / kerb',(-3.2,y,.082),(17.64,.16,.17),CURB)
for i in range(175):
    x,y=rng.uniform(-10.4,4),rng.uniform(-53.3,-36)
    r=rng.uniform(.11,1.53)
    pts=[]
    for j in range(18):
        a=math.tau*j/18
        d=rng.uniform(.47,1)*r
        pts.append((x+d*math.cos(a),y+d*.76*math.sin(a),.108+i*.00003))
    poly('Garden / thawing snow',SNOW,pts,[tuple(range(18))])
def winter_tree(x,y,h):
    base=Vector((x,y,.05))
    fork=base+Vector((rng.uniform(-.4,.4),.08,h*.28))
    tube('Garden / trunks',base,fork,h*.019,BARK)
    def branch(start,heading,rise,length,depth):
        end=start+Vector((math.cos(heading),math.sin(heading),rise)).normalized()*length
        tube('Garden / branches',start,end,h*.00135*1.74**depth,BARK,5)
        if depth:
            for side in (-1,1):
                branch(end,heading+side*rng.uniform(.21,.98),rng.uniform(.35,2),length*rng.uniform(.58,.81),depth-1)
    for j in range(6):branch(fork,j*math.pi/3,rng.uniform(.37,1.67),.31*h,4)
for x,y,h in [(-11,-42,5.8),(-8,-51,5.4),(-9,-48,6),(-6,-40,6.4),(-1,-47,5.1),(2,-39,4),(3,-51,3.3),(-26,-67.3,8),(-10,-67.3,7),(6,-67.3,9),(19,-67.3,7),(31,-67.3,8)]:
    winter_tree(x,y,h)
for x,y,h in [(-8,-41,2),(-6,-44,1.35),(1,-41,1.9),(3,-43,4.7),(-2,-38,1.6)]:
    tree(x,y,h)
# Distant orange window bays visible beyond the right tower in photos 1, 7 and 8.
box('Context / adjacent plot',(90,-8,-.23),(40,66,.44),GROUND)
for x,y,h in [(73,-15,5.2),(76,-20,5.6),(82,-12,4.9),(97,-13,4.5),(100,-14,5.2)]:
    tree(x,y,h,autumn=True)
box('Context / distant block',(85,5,6.2),(37,21,12.4),TILE)
box('Context / rooftop room',(76,6,13.55),(14,11,2.3),ROOF)
for height in (5.3,8.1,10.9):
    for i in range(18):
        x=67.58+2.04*i
        box('Context / south glazing',(x,-5.55,height),(1.59,.12,2.23),GLASS)
        box('Context / south fins',(x-.93,-5.68,height),(.36,.49,2.64),ORANGE)
    for i in range(10):
        y=-4.42+2.08*i
        box('Context / west glazing',(66.45,y,height),(.12,1.55,2.23),GLASS)
        box('Context / west fins',(66.32,y-.9,height),(.49,.34,2.64),ORANGE)
for z in (3.98,6.78,9.58,12.36):
    box('Context / reveals',(85,5,z),(37.82,21.82,.18),WHITE)
for x in (-7,-3,0,2):
    tube('Garden / stumps',(x,-50,.1),(x,-50,.31),.13,BARK)
tube('Garden / sign post',(-3,-52,.1),(-3,-52,.65),.022,METAL)
for x,z,r in [(-3,.72,.186),(-3.14,.84,.068),(-2.86,.84,.068)]:
    tube('Garden / marker',(x,-52,z),(x,-52.06,z),r,YELLOW,16)
for x in (-3.07,-2.93):tube('Garden / eyes',(x,-52.06,.74),(x,-52.07,.74),.024,INK)
# Build batched, named meshes. World-space planar UVs keep tile density consistent.
for (name,material),(verts,faces) in geometry.items():
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    mesh.validate(verbose=True)
    mesh.update()
    if name.startswith('Planting / foliage'):
        for face in mesh.polygons:face.use_smooth=True
    uv=mesh.uv_layers.new(name='SurfaceUV')
    for face in mesh.polygons:
        normal=face.normal
        for li in face.loop_indices:
            co=mesh.vertices[mesh.loops[li].vertex_index].co
            if abs(normal.z)>.7:
                u,v=co.x,co.y
            elif abs(normal.y)>.7:
                u,v=co.x,co.z
            else:
                u,v=co.y,co.z
            if material==TILE:
                uv.data[li].uv=(u/2.15,v/2.15)
            elif material==GROUND:
                uv.data[li].uv=(u/5.8,v/5.8)
            elif material==ROAD:
                uv.data[li].uv=(u/3.5,v/3.5)
            elif material==PAVER:
                uv.data[li].uv=(u/1.06,v/1.06)
            elif material in (GLASS,):
                uv.data[li].uv=(u/2.2,v/2.4)
            else:
                uv.data[li].uv=(u,v)
    obj=bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(materials[material])

# Convert lettering for portable glTF, including the Chinese dock identifiers.
for obj in list(bpy.context.scene.objects):
    if obj.type=='FONT':
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active=obj
        bpy.ops.object.convert(target='MESH')

bpy.ops.object.camera_add(location=(-135,-170,125))
cam=bpy.context.object
cam.name='Camera / photographed facade overview'
cam.rotation_euler=(Vector((-44,2,6))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.clip_end=600
cam.data.type='ORTHO'
cam.data.ortho_scale=302
bpy.context.scene.camera=cam
bpy.ops.object.light_add(type='AREA',location=(-45,-35,65))
bpy.context.object.data.energy=80000
bpy.context.object.data.shape='DISK'
bpy.context.object.data.size=42
bpy.ops.object.light_add(type='SUN',location=(0,0,30))
bpy.context.object.rotation_euler=(.4,-.4,-.3)
bpy.context.object.data.energy=2
scene=bpy.context.scene
world=scene.world
world.use_nodes=True
world.node_tree.nodes['Background'].inputs[0].default_value=(.55,.75,1,1)
world.node_tree.nodes['Background'].inputs[1].default_value=.5
scene.render.engine='CYCLES'
scene.cycles.samples=10
scene.cycles.use_denoising=True
scene.render.resolution_x=1600
scene.render.resolution_y=1000
scene.render.resolution_percentage=100
scene.view_settings.view_transform='AgX'
scene.render.image_settings.file_format='PNG'
scene.render.filepath=str(ROOT/'building-preview.png')
scene['reference_note']='Photo-guided campus. West hall wall aligned with the west office tower from the silver gate view. Rear hall extent, roof and hidden elevations inferred; not a survey model.'
bpy.ops.object.select_all(action='DESELECT')
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'logistics-building.blend'))
bpy.ops.export_scene.gltf(filepath=str(ROOT/'logistics-building.glb'),export_format='GLB',export_cameras=False,export_lights=False,export_extras=True)
mesh_count=sum(1 for o in scene.objects if o.type=='MESH')
triangles=sum(len(p.vertices)-2 for o in scene.objects if o.type=='MESH' for p in o.data.polygons)
(ROOT/'building-info.json').write_text(json.dumps({'meshObjects':mesh_count,'triangles':triangles,'glbBytes':(ROOT/'logistics-building.glb').stat().st_size,'sourcePhoto':'reference.jpg','additionalPhotos':['reference-right-bridge.jpg','reference-left-bridge.jpg','reference-ground-bridge.jpg','reference-right-warehouse.jpg','reference-front-entrance.jpg','reference-gate-1.jpg','reference-gate-2.jpg','reference-garden.jpg','reference-perimeter.jpg','reference-welcome.jpg'],'bridgeDeckMeters':5.4,'stairRisers':28,'roadsideGates':{'axis':'front boundary; same east-west road parallel to office facade','centers':[[cx,-66] for cx in GATES],'spacing':'provisional, not measured'},'layoutNote':'Guard booth and stair building share front line; booth front entry connects via internal west door to stairs, with separate one-way turnstile exit between booth and stairwell. Vehicle road passes under bridge. After the turnstile, turn left at the perimeter and leave via the right gate. Welcome screen faces this gate behind the parking area. The west hall wall aligns with the office tower at the silver gate. Dimensions remain inferred.','estimatedDimensionsMeters':{'frontage':round(34.5-west_end,2),'mainDepth':12,'mainHeight':16.7,'rearHallWidth':round(hall_width,2),'rearHallDepth':54,'rearHallHeight':14},'accuracy':'Photo-guided approximation; unobserved sides and dimensions inferred.'},indent=2),encoding='utf-8',newline='\n')
print('BUILDING_EXPORTED',mesh_count,triangles,flush=True)
if '--assets-only' in sys.argv: sys.exit(0)
bpy.ops.render.render(write_still=True)
print('BUILDING_RENDERED',flush=True)

# Additional close-up for reviewing the photographed pedestrian access.
cam.location=(-54,-44,18)
cam.rotation_euler=(Vector((-34,-16,5.5))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.ortho_scale=36
scene.render.resolution_x=1280
scene.render.resolution_y=960
scene.render.filepath=str(ROOT/'bridge-preview.png')
bpy.ops.render.render(write_still=True)
print('BRIDGE_RENDERED',flush=True)

cam.location=(89,-21,36)
cam.rotation_euler=(Vector((22,26,8))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.ortho_scale=83
scene.render.resolution_x=1440
scene.render.resolution_y=1000
scene.render.filepath=str(ROOT/'warehouse-preview.png')
bpy.ops.render.render(write_still=True)
print('WAREHOUSE_RENDERED',flush=True)

cam.location=(-30,-75,27)
cam.rotation_euler=(Vector((-32,-32,3.8))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.ortho_scale=62
scene.render.resolution_x=1440
scene.render.resolution_y=1100
scene.render.filepath=str(ROOT/'entrance-preview.png')
bpy.ops.render.render(write_still=True)
print('ENTRANCE_RENDERED',flush=True)

# Shared-road gate overview, exported model remains unchanged.
cam.location=(-115,-174,95)
cam.rotation_euler=(Vector((-44,-42,3))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.ortho_scale=270
scene.render.resolution_x=1500
scene.render.resolution_y=1000
scene.render.filepath=str(ROOT/'gates-preview.png')
bpy.ops.render.render(write_still=True)
print('GATES_RENDERED',flush=True)

# Review-only cutaway render: public model export above remains fully enclosed.
for obj in scene.objects:
    if any(tag in obj.name for tag in ('Entrance / guard booth roof','Entrance / booth roof cap','Entrance / stair enclosure front panels','Entrance / front panel horizontal joints','Entrance / front panel vertical joints')):
        obj.hide_render=True
paths=json.loads((ROOT/'circulation-layout.json').read_text(encoding='utf-8'))
FLOWBLUE=mat('Vehicle circulation blue',(.03,.35,.70),.5,emission=.5)
for key,material in (('entry',GREEN),('exit',ORANGE),('vehicles',FLOWBLUE)):
    points=paths[key] if key!='vehicles' else [(x,.10,z) for x,z in paths[key]]
    curve=bpy.data.curves.new('Review path '+key,'CURVE');curve.dimensions='3D';curve.bevel_depth=.045;curve.bevel_resolution=2
    spline=curve.splines.new('POLY');spline.points.add(len(points)-1)
    for dst,(x,h,z) in zip(spline.points,points):dst.co=(x+(-.12 if key=='exit' else 0),-z,h+(.04 if key=='exit' else 0),1)
    obj=bpy.data.objects.new('Review circulation '+key,curve);scene.collection.objects.link(obj);obj.data.materials.append(materials[material])
text('Review entry caption','进：正门 → 亭内左门' if FONT else 'IN: FRONT DOOR / LEFT DOOR',(-31,-35.8,3.9),.30,GREEN,font=FONT)
text('Review exit caption','出：单向旋转门' if FONT else 'OUT: TURNSTILE',(-38.5,-35.6,2.5),.30,ORANGE,font=FONT)
cam.location=(-22,-57,24)
cam.rotation_euler=(Vector((-36,-27,2.4))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.ortho_scale=30
scene.render.resolution_x=1440
scene.render.resolution_y=1100
scene.render.filepath=str(ROOT/'circulation-preview.png')
bpy.ops.render.render(write_still=True)
print('CIRCULATION_RENDERED',flush=True)
