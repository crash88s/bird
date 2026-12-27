package com.selvinmejia.aves.estacion;

import android.Manifest;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.MediaRecorder;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import java.io.File;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.json.JSONException;
import org.json.JSONObject;

/** Graba en bloques de 10 minutos con la pantalla apagada y los sube. Es un servicio en primer plano de micrófono: por
 *  eso Android lo deja seguir, y por eso siempre hay una notificación. */
public final class Servicio extends Service {
    static final String PARAR = "parar";
    private static final long BLOQUE = 600_000, LATIDO = 10_000, SILENCIO = 90_000;

    // lo que muestra la pantalla
    static volatile boolean vivo, silencio, subiendo;
    static volatile int pico, subidos;
    static volatile String red = "";

    private Ajustes aj;
    private HandlerThread hilo;
    private Handler h;
    private ScheduledExecutorService nube;
    private PowerManager.WakeLock despierto;

    // solo desde el hilo de grabación
    private MediaRecorder grabadora;
    private File archivo;
    private int picoBloque;
    private long ultimoSonido, ultimoReinicio;
    private final Runnable cortar = this::cortarBloque, latido = this::latir, ubicar = this::ubicar,
        reintentar = this::nuevoBloque;
    private Gps gps;

    // solo desde el hilo de la nube
    private long esperarHasta;
    private int espera;

    static void iniciar(Context c) { c.startForegroundService(new Intent(c, Servicio.class)); }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        if (aj == null) aj = new Ajustes(this);
        if (i != null && PARAR.equals(i.getAction())) {
            aj.activa(false);
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            return START_NOT_STICKY;
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                int tipo = ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
                    | (Gps.permiso(this) ? ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION : 0);
                startForeground(Avisos.ESCUCHANDO, Avisos.escuchando(this, texto()), tipo);
            } else {
                startForeground(Avisos.ESCUCHANDO, Avisos.escuchando(this, texto()));
            }
        } catch (RuntimeException e) {
            // Android 12+ no deja encender el micrófono desde el fondo (p. ej. tras cerrar la app por memoria)
            if (!vivo) { Avisos.tocar(this); stopSelf(); return START_NOT_STICKY; }
        }
        if (!aj.activa() || !Ajustes.APROBADA.equals(aj.estado())
            || checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!vivo) arrancar();
        else h.post(() -> { if (silencio || grabadora == null) nuevoBloque(); });  // la persona abrió la app: se reabre el micrófono
        return START_STICKY;
    }

    private void arrancar() {
        vivo = true;
        silencio = false;
        subidos = 0;
        despierto = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "aves:escuchar");
        despierto.acquire();
        hilo = new HandlerThread("grabar");
        hilo.start();
        h = new Handler(hilo.getLooper());
        nube = Executors.newSingleThreadScheduledExecutor();
        h.post(() -> {
            Cola.rescatar(this);
            ultimoSonido = SystemClock.elapsedRealtime();
            nuevoBloque();
            latir();
            ubicar();
        });
        nube.scheduleWithFixedDelay(this::subirSeguro, 5, 60, TimeUnit.SECONDS);
        nube.scheduleWithFixedDelay(() -> reportar(true), 10, 300, TimeUnit.SECONDS);
        Vigia.programar(this);
    }

    @Override public void onDestroy() {
        if (vivo) {
            vivo = false;
            pico = 0;
            h.removeCallbacksAndMessages(null);
            h.post(() -> {
                if (gps != null) gps.cancelar();
                cerrarBloque();
                hilo.quitSafely();
            });
            // un último intento de subir y avisar que se detuvo; lo que falte queda para la próxima
            nube.execute(() -> {
                try { hilo.join(5000); } catch (InterruptedException e) { }
                esperarHasta = 0;
                subirSeguro();
                if (!vivo) {  // si no la volvieron a encender mientras tanto
                    reportar(false);
                    Avisos.quitarEscuchando(this);
                }
                if (despierto.isHeld()) despierto.release();
            });
            nube.shutdown();  // los repetidos ya no corren; el último sí
        }
        super.onDestroy();
    }

    // ------------------------------------------------------------------ grabar
    private void nuevoBloque() {
        h.removeCallbacks(cortar);
        h.removeCallbacks(reintentar);
        cerrarBloque();
        boolean opus = Build.VERSION.SDK_INT >= 29;
        SimpleDateFormat f = new SimpleDateFormat("yyyyMMdd'T'HHmmss'Z'", Locale.US);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        long ahora = System.currentTimeMillis();
        String ub = aj.ubicacion();
        archivo = new File(Cola.carpeta(this, "grabando"),
            f.format(new Date(ahora)) + (opus ? ".ogg" : ".m4a") + (ub.isEmpty() ? "" : "@" + ub));
        MediaRecorder g = Build.VERSION.SDK_INT >= 31 ? new MediaRecorder(this) : new MediaRecorder();
        try {
            // VOICE_RECOGNITION: Android la entrega sin supresión de ruido ni ganancia automática, que "limpian"
            // justo los cantos agudos que busca BirdNET
            g.setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION);
            g.setOutputFormat(opus ? MediaRecorder.OutputFormat.OGG : MediaRecorder.OutputFormat.MPEG_4);
            g.setAudioEncoder(opus ? MediaRecorder.AudioEncoder.OPUS : MediaRecorder.AudioEncoder.AAC);
            g.setAudioChannels(1);
            g.setAudioSamplingRate(48000);
            g.setAudioEncodingBitRate(opus ? 64000 : 96000);
            g.setOutputFile(archivo.getPath());
            g.setOnErrorListener((x, a, b) -> h.post(this::nuevoBloque));
            g.prepare();
            g.start();
        } catch (IOException | RuntimeException e) {
            g.release();
            archivo.delete();
            archivo = null;
            h.postDelayed(reintentar, 30_000);  // otra app tiene el micrófono (una llamada, p. ej.)
            return;
        }
        grabadora = g;
        picoBloque = 0;
        long falta = BLOQUE - ahora % BLOQUE;  // cortes en :00, :10, :20…
        h.postDelayed(cortar, falta < 20_000 ? falta + BLOQUE : falta);
    }

    private void cortarBloque() {
        nuevoBloque();
        nube.execute(this::subirSeguro);
    }

    private void cerrarBloque() {
        if (grabadora == null) return;
        medir();
        boolean bien = true;
        try { grabadora.stop(); } catch (RuntimeException e) { bien = false; }  // no alcanzó a grabar nada
        grabadora.release();
        grabadora = null;
        if (bien && picoBloque > 0) Cola.agregar(this, archivo);
        else archivo.delete();  // silencio total: Android le quitó el micrófono, no hay nada que analizar
        archivo = null;
    }

    private void medir() {
        try {
            pico = grabadora.getMaxAmplitude();
        } catch (RuntimeException e) {
            pico = 0;
        }
        picoBloque = Math.max(picoBloque, pico);
        if (pico > 0) ultimoSonido = SystemClock.elapsedRealtime();
    }

    /** Cada 10 s: si el micrófono da cero absoluto (ni el ruido del propio aparato), Android lo tiene callado. */
    private void latir() {
        if (grabadora != null) medir();
        long t = SystemClock.elapsedRealtime();
        boolean mudo = t - ultimoSonido > SILENCIO;
        if (mudo && t - ultimoReinicio > 120_000) {
            ultimoReinicio = t;
            nuevoBloque();
        }
        if (mudo != silencio) {
            silencio = mudo;
            if (mudo) Avisos.atencion(this, "El micrófono no da sonido", "Toca aquí para reactivarlo. Si sigue igual, revisa que ninguna otra app lo esté usando.");
            else Avisos.quitar(this);
        }
        h.postDelayed(latido, LATIDO);
    }

    private void ubicar() {
        if (Gps.permiso(this)) {
            gps = Gps.pedir(this, hilo.getLooper(), 60_000, l -> { if (l != null) aj.ubicacion(Gps.texto(l)); });
        }
        h.postDelayed(ubicar, 30 * 60_000);
    }

    // ------------------------------------------------------------------ subir
    private void subirSeguro() {
        try { subir(); } catch (RuntimeException e) { }  // una excepción aquí detendría los reintentos para siempre
        subiendo = false;
        if (vivo) Avisos.actualizar(this, texto());
    }

    private void subir() {
        if (SystemClock.elapsedRealtime() < esperarHasta) return;
        for (File b : Cola.bloques(this)) {
            red = hayRed();
            if (!red.isEmpty()) return;
            subiendo = true;
            String n = Cola.nombre(b);
            Api.Respuesta r;
            try {
                r = Api.subir(b, n, n.endsWith(".ogg") ? "audio/ogg" : "audio/mp4", Cola.ubicacion(b), aj.clave());
            } catch (IOException e) {
                red = "Sin conexión con el diario: se reintenta solo";
                pausar();
                return;
            }
            if (r.codigo == 401) { baja(); return; }
            if (r.ok()) subidos++;
            else if (r.codigo >= 500 || r.codigo == 429 || r.codigo == 408 || r.codigo < 400) {
                red = "El servidor pidió esperar: se reintenta solo";
                pausar();
                return;
            }
            b.delete();  // subido, o un error que no se arregla reintentando
            espera = 0;
        }
    }

    private void pausar() {
        espera = Math.min(900, Math.max(30, espera * 2));
        esperarHasta = SystemClock.elapsedRealtime() + espera * 1000L;
    }

    /** "" si se puede subir ahora; si no, por qué. */
    private String hayRed() {
        ConnectivityManager cm = getSystemService(ConnectivityManager.class);
        NetworkCapabilities n = cm.getNetworkCapabilities(cm.getActiveNetwork());
        if (n == null || !n.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)) return "Sin internet: el audio espera en el teléfono";
        if (aj.soloWifi() && !n.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)) return "Esperando Wi-Fi para subir";
        return "";
    }

    private void baja() {
        aj.estado(Ajustes.BAJA);
        aj.activa(false);
        Avisos.atencion(this, "Tu estación fue dada de baja", "Ya no está escuchando. Si crees que es un error, pide un enlace nuevo.");
        stopSelf();
    }

    private void reportar(boolean grabando) {
        try {
            Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            JSONObject d = new JSONObject();
            d.put("grabando", grabando && !silencio).put("cola", Cola.bloques(this).length)
                .put("pantalla", getSystemService(PowerManager.class).isInteractive())
                .put("navegador", "App " + Config.VERSION + " · Android " + Build.VERSION.RELEASE);
            if (pico > 0) d.put("nivel_db", Math.round(200 * Math.log10(pico / 32768.0)) / 10.0);
            if (b != null) {
                d.put("bateria", Math.round(100f * b.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / Math.max(1, b.getIntExtra(BatteryManager.EXTRA_SCALE, 100))));
                d.put("cargando", b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0);
                d.put("temp_bateria", b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0);
            }
            if (Api.pedir("PUT", "/api/invitada/estado", aj.clave(), d).codigo == 401 && grabando) baja();
        } catch (IOException | JSONException | RuntimeException e) { }  // el próximo reporte sale en 5 minutos
    }

    private String texto() {
        int n = Cola.bloques(this).length;
        if (!red.isEmpty() && n > 0) return red + " (" + n + (n == 1 ? " bloque)" : " bloques)");
        return "Puedes apagar la pantalla. Subidos: " + subidos;
    }
}
