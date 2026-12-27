package com.selvinmejia.aves.estacion;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.Context;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import java.util.Locale;

/** Una sola lectura de la ubicación: escucha el GPS y la red a la vez y se queda con la más precisa. */
final class Gps implements LocationListener {
    interface Listo { void ubicacion(Location l); }  // null: no se pudo

    private final LocationManager lm;
    private final Handler h;
    private final Listo listo;
    private final Runnable vence = this::terminar;
    private Location mejor;
    private boolean fin;

    private Gps(Context c, Looper hilo, Listo listo) {
        lm = c.getSystemService(LocationManager.class);
        h = new Handler(hilo);
        this.listo = listo;
    }

    static boolean permiso(Context c) {
        return c.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
            || c.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    static boolean encendido(Context c) {
        LocationManager lm = c.getSystemService(LocationManager.class);
        return prov(lm, LocationManager.GPS_PROVIDER) || prov(lm, LocationManager.NETWORK_PROVIDER);
    }

    private static boolean prov(LocationManager lm, String p) {
        try { return lm.isProviderEnabled(p); } catch (RuntimeException e) { return false; }
    }

    @SuppressLint("MissingPermission")
    static Gps pedir(Context c, Looper hilo, long espera, Listo listo) {
        Gps g = new Gps(c, hilo, listo);
        boolean alguno = false;
        for (String p : new String[] { LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER }) {
            if (!prov(g.lm, p)) continue;
            // con permiso solo «aproximado», pedir el GPS lanza SecurityException: queda la red
            try { g.lm.requestLocationUpdates(p, 1000, 0, g, hilo); alguno = true; } catch (RuntimeException e) { }
        }
        g.h.postDelayed(g.vence, alguno ? espera : 0);
        return g;
    }

    @Override public void onLocationChanged(Location l) {
        if (fin) return;
        if (mejor == null || l.getAccuracy() <= mejor.getAccuracy()) mejor = l;
        if (mejor.getAccuracy() <= 60) terminar();
    }

    private void terminar() {
        if (fin) return;
        cancelar();
        listo.ubicacion(mejor);
    }

    void cancelar() {
        fin = true;
        h.removeCallbacks(vence);
        lm.removeUpdates(this);
    }

    // en Android viejo estos métodos no tienen versión por omisión
    @Override public void onStatusChanged(String p, int s, Bundle b) {}
    @Override public void onProviderEnabled(String p) {}
    @Override public void onProviderDisabled(String p) {}

    /** "lat,lon,precisión,epoch", como lo espera el Worker. Con 3 decimales (~100 m): el diario publica ~1 km. */
    static String texto(Location l) {
        return String.format(Locale.US, "%.3f,%.3f,%d,%d", l.getLatitude(), l.getLongitude(),
            Math.round(l.getAccuracy()), l.getTime() / 1000);
    }
}
