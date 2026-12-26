把 RST AI Copilot for Zabbix 的**发布签名公钥**（Ed25519，PEM）放到这个目录，文件名以 `.pem` 结尾，例如 `rst-zabbix-release-2026.pem`。升级助手（rst-zabbix-updater）和 relsign 编译时会把这里的所有公钥嵌入程序，用来校验 `latest.json`、离线交付包和镜像压缩包的签名。网关（Python）内置的是同一把公钥的副本：`poc/keys/rst-zabbix-release-2026.pem`，两处必须一致。

这把密钥只给本产品用，不和其他产品共用。

生成方式（在发布机上执行一次）：

```bash
cd updater
go run ./cmd/relsign keygen -out <仓库外的路径>/rst-zabbix-release-2026.key -pub internal/release/keys/rst-zabbix-release-2026.pem
cp internal/release/keys/rst-zabbix-release-2026.pem ../poc/keys/
```

- 只放公钥，绝不能提交私钥（`.gitignore` 已忽略 `*.key`）。私钥离线保管，签名时通过 `RST_ZABBIX_RELEASE_KEY=<私钥路径>` 或 `-key` 使用。
- 目录里没有公钥时，构建出的程序无法校验任何发布签名，一键升级不可用。
- 密钥轮换：新公钥先随一个版本发布（新旧公钥同时保留，网关侧同样），之后才用新私钥签名；旧公钥保留到不再支持从旧版本直接升级为止。
