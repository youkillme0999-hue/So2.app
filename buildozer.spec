[app]
title = Meridian SO2 ID Checker
package.name = so2idchecker
package.domain = org.meridian
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0.0
requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0,requests==2.32.3,urllib3==2.2.3,idna,charset-normalizer,certifi
orientation = portrait
fullscreen = 0

# Requests needs Android's INTERNET permission.
android.permissions = INTERNET
android.api = 34
android.minapi = 23
android.ndk_api = 23
android.archs = arm64-v8a
android.accept_sdk_license = True
android.ndk = 25b
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 0
