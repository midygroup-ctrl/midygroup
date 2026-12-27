# nyujoohaen.com：官网的更新

这里放两样东西：站主已经确认过的改动，和把它们换到官网上的小程序。

- `setup.sh`：在官网的服务器上运行一次，装好 `update.py` 和一个定时。装在别的服务器上会自己停下，不留东西。
- `update.py`：每 5 分钟看一次 `release.json`。有新的一项，就先核对，把旧文件留一份，再换上，然后像客人一样打开网站检查；有不对的，自动换回旧文件。它只收网页、程序、图片，不收在服务器上运行的命令；只能写官网的网页文件夹和它自己的文件夹，后台不碰。
- `release.json`：已经确认、可以上线的改动，一项一个包。
- `CHANGELOG.md`：每一项改了什么、什么时候上线。

换得怎么样，看 https://nyujoohaen.com/update-status.txt

拆掉这个小程序（网站保持当时的样子）：

```
curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/nyujoohaen-update/setup.sh | bash -s remove
```

这里没有密码、密钥和个人资料。
