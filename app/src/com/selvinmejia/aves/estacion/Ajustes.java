package com.selvinmejia.aves.estacion;

import android.content.Context;
import android.content.SharedPreferences;
import java.security.SecureRandom;

/** Lo que la app recuerda en este teléfono. La clave identifica a la estación: la inventa el propio teléfono (o llega
 *  en una invitación) y el servidor solo guarda su huella. */
final class Ajustes {
    static final String NADA = "", PENDIENTE = "pendiente", APROBADA = "aprobada", RECHAZADA = "rechazada", BAJA = "baja";
    private static final String LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";
    private final SharedPreferences p;

    Ajustes(Context c) { p = c.getApplicationContext().getSharedPreferences("estacion", Context.MODE_PRIVATE); }

    static String claveNueva() {
        SecureRandom azar = new SecureRandom();
        StringBuilder s = new StringBuilder("inv_");
        for (int i = 0; i < 32; i++) s.append(LETRAS.charAt(azar.nextInt(LETRAS.length())));
        return s.toString();
    }

    String clave() { return p.getString("clave", ""); }
    String estado() { return p.getString("estado", NADA); }
    String nombre() { return p.getString("nombre", ""); }
    String id() { return p.getString("id", ""); }
    boolean activa() { return p.getBoolean("activa", false); }
    boolean soloWifi() { return p.getBoolean("solo_wifi", true); }
    /** La última ubicación, "lat,lon,precisión,epoch", para los bloques que se graben sin una nueva. */
    String ubicacion() { return p.getString("ubicacion", ""); }

    void clave(String v) { p.edit().putString("clave", v).commit(); }  // commit: no puede perderse después de enviarla
    void estado(String v) { p.edit().putString("estado", v).apply(); }
    void estacion(String id, String nombre) { p.edit().putString("id", id).putString("nombre", nombre).apply(); }
    void activa(boolean v) { p.edit().putBoolean("activa", v).commit(); }
    void soloWifi(boolean v) { p.edit().putBoolean("solo_wifi", v).apply(); }
    void ubicacion(String v) { p.edit().putString("ubicacion", v).apply(); }
}
