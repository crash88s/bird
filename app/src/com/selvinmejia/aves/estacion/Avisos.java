package com.selvinmejia.aves.estacion;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;

final class Avisos {
    static final int ESCUCHANDO = 1, ATENCION = 2;

    private Avisos() {}

    private static NotificationManager nm(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("escuchando", "Escuchando aves", NotificationManager.IMPORTANCE_LOW));
        nm.createNotificationChannel(new NotificationChannel("atencion", "Pide atención", NotificationManager.IMPORTANCE_HIGH));
        return nm;
    }

    private static Notification.Builder base(Context c, String canal, String titulo, String texto) {
        nm(c);
        Intent abrir = new Intent(c, Principal.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return new Notification.Builder(c, canal).setSmallIcon(R.drawable.aviso).setColor(0xFF1B8A5A)
            .setContentTitle(titulo).setContentText(texto).setStyle(new Notification.BigTextStyle().bigText(texto))
            .setContentIntent(PendingIntent.getActivity(c, 0, abrir, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
    }

    static Notification escuchando(Context c, String texto) {
        return base(c, "escuchando", "Escuchando aves", texto).setOngoing(true).setOnlyAlertOnce(true).build();
    }

    static void actualizar(Context c, String texto) { nm(c).notify(ESCUCHANDO, escuchando(c, texto)); }

    static void atencion(Context c, String titulo, String texto) {
        nm(c).notify(ATENCION, base(c, "atencion", titulo, texto).setAutoCancel(true).setOnlyAlertOnce(true).build());
    }

    static void tocar(Context c) {
        atencion(c, "La estación dejó de escuchar", "Toca aquí para que siga. Android no deja que la app encienda sola el micrófono.");
    }

    static void quitar(Context c) { nm(c).cancel(ATENCION); }

    static void quitarEscuchando(Context c) { nm(c).cancel(ESCUCHANDO); }
}
