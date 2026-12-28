package io.github.kunjan2003.traceleaf.core;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;

import javax.crypto.AEADBadTagException;
import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** AES-256-GCM with a key made from a password by scrypt. The same format as vault.py, so files open in both apps. */
public final class Box {
    public static final int COST = 1 << 17;
    private static final byte[] LABEL = "traceleaf-1".getBytes(StandardCharsets.UTF_8);

    public static class WrongPassword extends Exception {
        public WrongPassword() { super("The password is wrong or the data was changed."); }
    }

    public final byte[] salt;
    private final int cost;
    private final SecretKeySpec key;

    public Box(String password, byte[] salt, int cost) throws GeneralSecurityException {
        if (cost < 1 << 14 || cost > 1 << 20 || Integer.bitCount(cost) != 1) throw new GeneralSecurityException("Unsupported encryption settings");
        if (salt == null) new SecureRandom().nextBytes(salt = new byte[16]);
        this.salt = salt;
        this.cost = cost;
        key = new SecretKeySpec(scrypt(password.getBytes(StandardCharsets.UTF_8), salt, cost, 8), "AES");
    }

    public JSONObject seal(JSONObject value) throws GeneralSecurityException, JSONException {
        byte[] nonce = new byte[12];
        new SecureRandom().nextBytes(nonce);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key, new GCMParameterSpec(128, nonce));
        cipher.updateAAD(LABEL);
        byte[] data = cipher.doFinal(value.toString().getBytes(StandardCharsets.UTF_8));
        return new JSONObject().put("v", 1).put("salt", Base64.encode(salt)).put("cost", cost).put("nonce", Base64.encode(nonce)).put("data", Base64.encode(data));
    }

    public JSONObject open(JSONObject sealed) throws GeneralSecurityException, JSONException, WrongPassword {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, Base64.decode(sealed.getString("nonce"))));
        cipher.updateAAD(LABEL);
        try {
            return new JSONObject(new String(cipher.doFinal(Base64.decode(sealed.getString("data"))), StandardCharsets.UTF_8));
        } catch (AEADBadTagException error) {
            throw new WrongPassword();
        }
    }

    public static Box forSealed(String password, JSONObject sealed) throws GeneralSecurityException, JSONException {
        return new Box(password, Base64.decode(sealed.getString("salt")), sealed.getInt("cost"));
    }

    public boolean fits(JSONObject sealed) throws JSONException {
        return Arrays.equals(salt, Base64.decode(sealed.getString("salt"))) && cost == sealed.getInt("cost");
    }

    // scrypt (RFC 7914) with p = 1 and a 32-byte result

    private static byte[] pbkdf2(byte[] password, byte[] salt, int length) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(password.length == 0 ? new byte[1] : password, "HmacSHA256"));
        byte[] out = new byte[length];
        for (int block = 1, at = 0; at < length; block++, at += 32) {
            mac.update(salt);
            byte[] part = mac.doFinal(new byte[] {(byte) (block >>> 24), (byte) (block >>> 16), (byte) (block >>> 8), (byte) block});
            System.arraycopy(part, 0, out, at, Math.min(32, length - at));
        }
        return out;
    }

    static byte[] scrypt(byte[] password, byte[] salt, int n, int r) throws GeneralSecurityException {
        byte[] start = pbkdf2(password, salt, 128 * r);
        int words = 32 * r;
        int[] x = new int[words], y = new int[words], scratch = new int[16];
        for (int i = 0; i < words; i++)
            x[i] = start[4 * i] & 255 | (start[4 * i + 1] & 255) << 8 | (start[4 * i + 2] & 255) << 16 | start[4 * i + 3] << 24;
        // Kept in pieces, because a phone may not have one free block this large.
        int[][] table = new int[n][];
        for (int i = 0; i < n; i++) {
            table[i] = x.clone();
            mix(x, y, scratch, r);
            int[] swap = x; x = y; y = swap;
        }
        for (int i = 0; i < n; i++) {
            int[] row = table[x[words - 16] & n - 1];
            for (int k = 0; k < words; k++) x[k] ^= row[k];
            mix(x, y, scratch, r);
            int[] swap = x; x = y; y = swap;
        }
        byte[] end = new byte[128 * r];
        for (int i = 0; i < words; i++)
            for (int k = 0; k < 4; k++) end[4 * i + k] = (byte) (x[i] >>> 8 * k);
        return pbkdf2(password, end, 32);
    }

    private static void mix(int[] in, int[] out, int[] t, int r) {
        System.arraycopy(in, 32 * r - 16, t, 0, 16);
        for (int block = 0; block < 2 * r; block++) {
            for (int i = 0; i < 16; i++) t[i] ^= in[16 * block + i];
            salsa(t);
            System.arraycopy(t, 0, out, 16 * (block / 2 + (block % 2) * r), 16);
        }
    }

    private static void salsa(int[] b) {
        int[] x = b.clone();
        for (int i = 0; i < 4; i++) {
            for (int c = 0; c < 4; c++) quarter(x, c * 5, (c * 5 + 4) % 16, (c * 5 + 8) % 16, (c * 5 + 12) % 16);
            for (int c = 0; c < 4; c++) quarter(x, c * 5, c * 4 + (c + 1) % 4, c * 4 + (c + 2) % 4, c * 4 + (c + 3) % 4);
        }
        for (int i = 0; i < 16; i++) b[i] += x[i];
    }

    private static void quarter(int[] x, int a, int b, int c, int d) {
        x[b] ^= Integer.rotateLeft(x[a] + x[d], 7);
        x[c] ^= Integer.rotateLeft(x[b] + x[a], 9);
        x[d] ^= Integer.rotateLeft(x[c] + x[b], 13);
        x[a] ^= Integer.rotateLeft(x[d] + x[c], 18);
    }
}
