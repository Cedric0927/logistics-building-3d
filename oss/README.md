# 在 Three.js 网站中加载 OSS 压缩模型

适用模型版本为 v1.12.1。本目录包含预压缩的模型、[校验清单](manifest.json)与接入说明。网站只需加载建筑和设备两个文件，无需上传照片、Blender 源文件或仓库自带的演示网页。

## 选择一组文件

| 目录 | 传输体积合计 | 用途 | HTTP 标准属性 Content-Encoding |
| --- | ---: | --- | --- |
| [br/](br/) | 5.66 MB | HTTPS 网站，客户端支持 Brotli | br |
| [gzip/](gzip/) | 10.80 MB | 需要兼容更多客户端时 | gzip |

两种版本均无损。原始两个文件共 38.91 MB。以上数字按十进制计算，未包含 HTTP 头。两套各自可独立使用，页面只请求其中一套。若需要根据浏览器自动选择，请由 CDN 按 Accept-Encoding 协商并配置相应缓存策略，不要固定给所有客户端发 br。

## 上传与接入

1. 从仓库下载上表中某个目录的两个文件。保留 `.glb.br` 或 `.glb.gz` 文件的压缩状态。先上传到新的版本目录，例如 `models/v1.12.1/br/`。保留线上旧文件用于回退。
2. 给两个对象设置 HTTP 标准属性 Content-Type 为 model/gltf-binary，Content-Encoding 按上表填写。不要使用 x-oss-meta- 前缀的自定义属性。未压缩的原始 .glb 不可加上述压缩头。若接入 CDN，确认 CDN 保留对应响应头且没有重复压缩。若采用阿里云 OSS，可查阅[对象元数据设置文档](https://help.aliyun.com/zh/oss/user-guide/manage-object-metadata-10/)。
3. 保持现有访问控制。跨域使用时允许公司网站实际来源的 GET 请求。若用签名 URL，按原方式为两个新对象签名。沿用公司对访问权限和缓存的要求。
4. 直接替换现有 GLTFLoader 的两个地址，保留场景、相机和动画代码。浏览器按响应头解压，无需改造模型或引入解码器。如果已有两个独立的签名 URL，请用它们替换下方的路径拼接。

```js
// 在原有 async 加载函数中使用已创建的 GLTFLoader 实例 loader
const base = 'https://assets.example.com/models/v1.12.1/br/';
const [building, equipment] = await Promise.all([
  loader.loadAsync(base + 'logistics-building.glb.br'),
  loader.loadAsync(base + 'refined-equipment.glb.br')
]);
// 继续复用原来的 building.scene 和 equipment.scene 处理逻辑
```

如果改用 Gzip，将示例中的目录换成 `gzip/`，两个文件的后缀换成 `.glb.gz`，并将两个对象的 `Content-Encoding` 都设为 `gzip`。

如果公司域名只允许 .glb 后缀，可以把压缩后的对象键改成以 .glb 结尾，并同步改 URL。保持正确的 Content-Encoding，文件本身不要解压。

## 上线前检查

在 Chrome 开发者工具的网络面板勾选停用缓存，重新载入页面。检查两个模型的最终响应头和传输大小。Brotli 版建筑约 4.98 MB、设备约 0.68 MB。浏览器解码后分别为 33,862,376 和 5,046,348 字节。若出现解析错误，检查是否返回登录页、跨域错误、编码头丢失或重复压缩。若传输已很快但画面仍然迟迟不出现，进一步检查 Three.js 解析、纹理上传和首次渲染的耗时。

manifest.json 中保存压缩前后的 SHA-256 值。可在公司网站开发者工具中按需运行以下校验，仅用于排查，会重新下载模型，不要放到正式加载流程里。使用实际模型地址替换示例地址。

```js
async function checkModel(url, expected) {
  const r = await fetch(url, {cache: 'no-store'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const bytes = await r.arrayBuffer();
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  const actual = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join('');
  console.log({bytes: bytes.byteLength, matchesOriginal: actual === expected});
}
await checkModel('https://assets.example.com/models/v1.12.1/br/logistics-building.glb.br',
  '0fcf22a3734c3338c66eb152f30b327289bca69fb39a8558d320a0719ab67324');
await checkModel('https://assets.example.com/models/v1.12.1/br/refined-equipment.glb.br',
  '7096c2f94eeccd66a5dfbe09197d2fee73eafd378c1f31ef66b3f3a102d9b8be');
```

## 更新模型与验证

从仓库根目录运行以下命令，使用 Node.js 20 或更高版本，无需安装额外依赖。

```sh
npm run build:oss
node verify.mjs --update
npm test
```

生成脚本仅读取 `logistics-building.glb` 和 `refined-equipment.glb`，写入 `oss/br/`、`oss/gzip/` 与 `oss/manifest.json`。更新模型时请同步更新部署路径、文档中的体积和示例校验值。新版本验证完毕后再切换线上 URL。

如需只读校验，运行 `npm run verify:oss`。脚本会检查清单中的文件大小、SHA-256 和响应头配置，解压全部四个文件并逐字节比对原始 GLB。已部署的实际响应头仍需在浏览器中确认。

## 已验证的范围

本地 Chrome 使用两个不同端口模拟网站与对象存储，加载器为项目自带的 Three.js GLTFLoader。Brotli 与 Gzip 均通过传输大小、解码字节数和 SHA-256 一致性检查。建筑解析出 1,048 个网格和 585,410 个三角面，设备解析出 88 个网格和 128,866 个三角面，关键动画节点存在。公司线上域名、CDN 与页面加载耗时未实测。
