package com.kredo.app

import android.os.Build
import android.os.Handler
import android.os.Looper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec

/**
 * Fingerprint / face unlock. The private key is made inside the phone's secure hardware, can't be copied out, and signs only
 * right after a successful fingerprint or face check. Adding a new fingerprint to the phone destroys the key, so someone who
 * enrols their own finger can't open Kredo with it.
 */
class KredoBiometric(private val activity: FragmentActivity) : MethodChannel.MethodCallHandler {
    private val store: KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    private val main = Handler(Looper.getMainLooper())

    private fun available() = BiometricManager.from(activity).canAuthenticate(BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS
    private fun ours() = store.aliases().toList().filter { it.startsWith(PREFIX) }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "available" -> result.success(available())
            "hasKey" -> result.success(ours().isNotEmpty())
            "create" -> create(call.argument<String>("id")!!, result)
            "sign" -> sign(call.argument<List<String>>("ids")!!, call.argument<ByteArray>("data")!!, result)
            else -> result.notImplemented()
        }
    }

    /** Makes the key, then asks for one fingerprint so that nobody can turn this on for a finger that doesn't work. */
    private fun create(id: String, result: MethodChannel.Result) = guarded(result) {
        val old = ours()
        val public = try { generate(id, true) } catch (_: Exception) { generate(id, false) }
        val key = store.getKey(PREFIX + id, null) as PrivateKey
        ask("Turn on biometric unlock", key, result, onStop = { store.deleteEntry(PREFIX + id) }) {
            it.update(id.toByteArray())
            it.sign()
            old.forEach(store::deleteEntry)
            fixed(public.w.affineX) + fixed(public.w.affineY)
        }
    }

    private fun sign(ids: List<String>, data: ByteArray, result: MethodChannel.Result) = guarded(result) {
        val id = ids.firstOrNull { store.containsAlias(PREFIX + it) }
        if (id == null) {
            result.error(GONE, null, null)
        } else {
            ask("Unlock Kredo", store.getKey(PREFIX + id, null) as PrivateKey, result) {
                it.update(data)
                mapOf("id" to id, "signature" to it.sign())
            }
        }
    }

    private fun generate(id: String, strongBox: Boolean): ECPublicKey {
        val spec = KeyGenParameterSpec.Builder(PREFIX + id, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
        if (Build.VERSION.SDK_INT >= 30) spec.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
        if (strongBox && Build.VERSION.SDK_INT >= 28) spec.setIsStrongBoxBacked(true)
        return KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").run {
            initialize(spec.build())
            generateKeyPair().public as ECPublicKey
        }
    }

    /** Shows the phone's own fingerprint sheet; `use` runs with a signature that it has unlocked. */
    private fun ask(title: String, key: PrivateKey, result: MethodChannel.Result, onStop: () -> Unit = {}, use: (Signature) -> Any) {
        val signature = Signature.getInstance("SHA256withECDSA").apply { initSign(key) }
        val prompt = BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(done: BiometricPrompt.AuthenticationResult) =
                guarded(result) { result.success(use(done.cryptoObject!!.signature!!)) }

            // A wrong finger keeps the sheet open; this is called when it closes without a match.
            override fun onAuthenticationError(code: Int, message: CharSequence) {
                onStop()
                result.error(CANCELLED, message.toString(), null)
            }
        })
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle(title)
            .setNegativeButtonText("Use MPIN")
            .setAllowedAuthenticators(BIOMETRIC_STRONG)
            .setConfirmationRequired(false)
            .build()
        main.post { prompt.authenticate(info, BiometricPrompt.CryptoObject(signature)) }
    }

    private fun guarded(result: MethodChannel.Result, run: () -> Unit) = try {
        run()
    } catch (e: KeyPermanentlyInvalidatedException) {
        ours().forEach(store::deleteEntry)
        result.error(GONE, null, null)
    } catch (e: Exception) {
        result.error("FAILED", e.javaClass.simpleName, null)
    }

    /** A coordinate as exactly 32 bytes. */
    private fun fixed(n: BigInteger): ByteArray {
        val raw = n.toByteArray().dropWhile { it == 0.toByte() }.toByteArray()
        return ByteArray(32 - raw.size) + raw
    }

    companion object {
        private const val PREFIX = "kredo_bio_"
        private const val CANCELLED = "CANCELLED"
        private const val GONE = "KEY_GONE"
    }
}
