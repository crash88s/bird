package com.selvinmejia.aves.estacion;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/** Los pedidos al Worker (worker/src/index.js). Nunca desde el hilo de la pantalla. */
final class Api {
    static final class Respuesta {
        final int codigo;
        final JSONObject datos;
        Respuesta(int codigo, JSONObject datos) { this.codigo = codigo; this.datos = datos; }
        boolean ok() { return codigo >= 200 && codigo < 300; }
        String error() { return datos.optString("error", "el servidor respondió " + codigo); }
    }

    private Api() {}

    static Respuesta pedir(String metodo, String ruta, String clave, JSONObject cuerpo) throws IOException {
        HttpURLConnection c = abrir(metodo, ruta, clave);
        try {
            if (cuerpo != null) {
                byte[] b = cuerpo.toString().getBytes(StandardCharsets.UTF_8);
                c.setRequestProperty("Content-Type", "application/json");
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(b.length);
                try (OutputStream o = c.getOutputStream()) { o.write(b); }
            }
            return leer(c);
        } finally {
            c.disconnect();
        }
    }

    static Respuesta subir(File bloque, String nombre, String tipo, String ubicacion, String clave) throws IOException {
        HttpURLConnection c = abrir("PUT", "/api/invitada/subir/" + nombre, clave);
        try {
            c.setRequestProperty("Content-Type", tipo);
            if (!ubicacion.isEmpty()) c.setRequestProperty("X-Ubicacion", ubicacion);
            c.setDoOutput(true);
            c.setFixedLengthStreamingMode(bloque.length());
            try (InputStream i = new FileInputStream(bloque); OutputStream o = c.getOutputStream()) { copiar(i, o); }
            return leer(c);
        } finally {
            c.disconnect();
        }
    }

    private static HttpURLConnection abrir(String metodo, String ruta, String clave) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(Config.SITIO + ruta).openConnection();
        c.setRequestMethod(metodo);
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        c.setInstanceFollowRedirects(false);  // la clave no viaja a otra dirección
        c.setUseCaches(false);
        c.setRequestProperty("Authorization", "Bearer " + clave);
        c.setRequestProperty("User-Agent", "EstacionAves/" + Config.VERSION);
        return c;
    }

    private static Respuesta leer(HttpURLConnection c) throws IOException {
        int codigo = c.getResponseCode();
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        InputStream i = codigo >= 400 ? c.getErrorStream() : c.getInputStream();
        if (i != null) try (InputStream e = i) { copiar(e, b); }
        JSONObject d;
        try { d = new JSONObject(new String(b.toByteArray(), StandardCharsets.UTF_8)); }
        catch (JSONException e) {
            // un portal de Wi-Fi (hotel, café) contesta 200 con su propia página: eso no es el servidor
            if (codigo < 400) throw new IOException("respuesta que no es del servidor");
            d = new JSONObject();
        }
        return new Respuesta(codigo, d);
    }

    private static void copiar(InputStream i, OutputStream o) throws IOException {
        byte[] b = new byte[16384];
        for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
    }
}
