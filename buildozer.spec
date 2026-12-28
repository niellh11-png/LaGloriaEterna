[app]

title = La Gloria Eterna
package.name = lagloriaeterna
package.domain = org.lagloriaeterna

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,csv,gz
source.include_patterns = core/*,assets/*,assets/crests/*

version = 0.1.0
requirements = python3,kivy
p4a.branch = develop

orientation = portrait
fullscreen = 0

android.permissions = INTERNET
android.api = 33
android.minapi = 21
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

[buildozer]

log_level = 2
warn_on_root = 1
