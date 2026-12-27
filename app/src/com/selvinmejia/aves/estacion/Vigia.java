package com.selvinmejia.aves.estacion;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.SystemClock;
import java.io.IOException;

/** Cada 15 minutos (y al encender el teléfono): si debía estar escuchando y no lo está, avisa; si hay una solicitud
 *  pendiente, pregunta si ya la aprobaron. */
public final class Vigia extends BroadcastReceiver {
    static void programar(Context c) {
        PendingIntent pi = PendingIntent.getBroadcast(c, 1, new Intent(c, Vigia.class), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        c.getSystemService(AlarmManager.class).setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP,
            SystemClock.elapsedRealtime() + 15 * 60_000, pi);
    }

    @Override public void onReceive(Context c, Intent i) {
        Ajustes aj = new Ajustes(c);
        boolean pendiente = Ajustes.PENDIENTE.equals(aj.estado());
        if (!aj.activa() && !pendiente) return;
        programar(c);
        if (aj.activa() && !Servicio.vivo) {
            if (Build.VERSION.SDK_INT < 30) {
                try { Servicio.iniciar(c); return; } catch (RuntimeException e) { }
            }
            Avisos.tocar(c);  // Android 11+: el micrófono solo se enciende con la app abierta
        }
        if (pendiente) {
            PendingResult r = goAsync();
            new Thread(() -> {
                try {
                    consultar(aj);
                    if (Ajustes.APROBADA.equals(aj.estado())) Avisos.atencion(c, "¡Tu estación fue aprobada!", "Toca aquí para empezar a escuchar aves.");
                } catch (IOException e) {
                } finally { r.finish(); }
            }).start();
        }
    }

    /** Pregunta al servidor cómo va esta clave y lo anota. */
    static void consultar(Ajustes aj) throws IOException {
        Api.Respuesta r = Api.pedir("GET", "/api/solicitud", aj.clave(), null);
        if (!r.ok()) return;
        String e = r.datos.optString("estado");
        if (e.equals("ninguna")) aj.estado(Ajustes.NADA);  // venció sin respuesta (30 días)
        else if (!e.isEmpty()) aj.estado(e);
        if (e.equals(Ajustes.APROBADA)) aj.estacion(r.datos.optString("id"), r.datos.optString("nombre"));
    }
}
