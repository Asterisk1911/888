[app]
title = MTProto Manager
package.name = mtprotomanager
package.domain = org.mtproto

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json
source.include_patterns = assets/*

version = 1.0.0

requirements = python3,kivy==2.3.0,requests,urllib3,certifi,charset-normalizer,idna,pillow,six,openssl

orientation = portrait
fullscreen = 0

icon.filename = assets/icon.png
presplash.filename = assets/presplash.png

android.permissions = INTERNET,ACCESS_NETWORK_STATE
android.api = 33
android.minapi = 21
android.ndk_api = 21
android.archs = arm64-v8a
android.accept_sdk_license = True
android.release_artifact = apk
android.allow_backup = True

p4a.branch = develop
p4a.bootstrap = sdl2

[buildozer]
log_level = 2
warn_on_root = 0
