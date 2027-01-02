# Add project specific ProGuard rules here.
# By default, the flags in this file are appended to flags specified
# in /usr/local/Cellar/android-sdk/24.3.3/tools/proguard/proguard-android.txt
# You can edit the include path and order by changing the proguardFiles
# directive in build.gradle.
#
# For more details, see
#   http://developer.android.com/guide/developing/tools/proguard.html

# react-native-reanimated
-keep class com.swmansion.reanimated.** { *; }
-keep class com.facebook.react.turbomodule.** { *; }

# [v2.3] Con R8 activo (gradle.properties). React Native llama por reflexión a los
# métodos marcados con @ReactMethod / @ReactProp: no se deben renombrar ni borrar.
-keepclassmembers class * {
    @com.facebook.react.bridge.ReactMethod *;
    @com.facebook.react.uimanager.annotations.ReactProp *;
    @com.facebook.react.uimanager.annotations.ReactPropGroup *;
}
# Módulo nativo propio (RecreateActivityModule) y su paquete
-keep class com.caseritoai.app.** { *; }
-dontwarn com.facebook.react.**

# Add any project specific keep options here:
