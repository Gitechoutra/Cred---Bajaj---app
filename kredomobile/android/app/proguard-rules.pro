# Razorpay Checkout (https://razorpay.com/docs/payments/payment-gateway/android-integration/standard/)
-keepattributes *Annotation*
-keepattributes JavascriptInterface
-dontwarn com.razorpay.**
-keep class com.razorpay.** { *; }
-dontwarn proguard.annotation.**
-keepclasseswithmembers class * {
    public void onPayment*(...);
}
