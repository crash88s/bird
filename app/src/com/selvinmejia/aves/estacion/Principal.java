package com.selvinmejia.aves.estacion;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.location.Location;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.InputFilter;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import java.io.IOException;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONException;
import org.json.JSONObject;

/** La única pantalla: sumarse (solicitud con GPS o invitación), esperar la aprobación y escuchar. */
public final class Principal extends Activity {
    private static final int FONDO = 0xFF121611, TARJETA = 0xFF1C211B, CREMA = 0xFFECE6D6, TENUE = 0xFF9AA38F,
        VERDE = 0xFF8FD17F, AMBAR = 0xFFF3C24C, ROJO = 0xFFF08A7E;
    private static final int PIDE_GPS = 1, PIDE_ESCUCHAR = 2;
    private static final Pattern CLAVE = Pattern.compile("inv_[A-Za-z0-9]{32}(?![A-Za-z0-9])");

    private final Handler h = new Handler(Looper.getMainLooper());
    private final Runnable tic = this::tic;
    private Ajustes aj;
    private LinearLayout caja;
    private boolean visible, consultando;
    private int cuenta;

    // solicitud
    private String nombreEscrito = "";
    private boolean acepto, enviando, buscando;
    private Location punto;
    private Gps gps;
    private TextView gpsTxt, mensaje;
    private Button gpsBoton, enviar;

    // escuchando
    private TextView estadoTxt, detalleTxt, datosTxt;
    private ProgressBar nivel;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        aj = new Ajustes(this);
        ScrollView s = new ScrollView(this);
        s.setBackgroundColor(FONDO);
        s.setFillViewport(true);
        caja = new LinearLayout(this);
        caja.setOrientation(LinearLayout.VERTICAL);
        caja.setPadding(dp(22), dp(28), dp(22), dp(28));
        s.addView(caja);
        setContentView(s);
        pintar();
    }

    @Override protected void onResume() {
        super.onResume();
        visible = true;
        // con la app abierta Android sí deja encender el micrófono: si debía estar escuchando, se reanuda aquí
        if (aj.activa() && tiene(Manifest.permission.RECORD_AUDIO)) escuchar();
        else if (!aj.clave().isEmpty()) consultar();
        pintar();
        h.post(tic);
    }

    @Override protected void onPause() {
        visible = false;
        h.removeCallbacks(tic);
        super.onPause();
    }

    @Override protected void onDestroy() {
        if (gps != null) gps.cancelar();
        super.onDestroy();
    }

    private void tic() {
        if (!visible) return;
        cuenta++;
        if (Ajustes.PENDIENTE.equals(aj.estado()) && cuenta % 20 == 0) consultar();
        if (estadoTxt != null) refrescar();
        h.postDelayed(tic, 1000);
    }

    // ------------------------------------------------------------------ qué pantalla toca
    private void pintar() {
        caja.removeAllViews();
        estadoTxt = null;
        mensaje = null;
        ImageView ave = new ImageView(this);
        ave.setImageResource(R.mipmap.icono);
        caja.addView(ave, new LinearLayout.LayoutParams(dp(64), dp(64)));
        switch (aj.estado()) {
            case Ajustes.PENDIENTE: pantallaEspera(); break;
            case Ajustes.APROBADA: pantallaEscuchar(); break;
            case Ajustes.RECHAZADA:
                titulo("Tu solicitud no fue aprobada");
                texto("Si crees que es un error, escribe a info@selvinmejia.com. Si te mandan una invitación, úsala aquí.");
                boton("Tengo invitación", true, v -> pedirInvitacion());
                break;
            case Ajustes.BAJA:
                titulo("Esta estación fue dada de baja");
                texto("Ya no escucha ni sube audio. Lo que escuchó sigue en el diario. Para volver, pide un enlace nuevo y ábrelo aquí.");
                boton("Tengo un enlace nuevo", true, v -> pedirInvitacion());
                break;
            default: pantallaSumarse();
        }
    }

    // ------------------------------------------------------------------ sumarse
    private void pantallaSumarse() {
        titulo("Escucha aves con este teléfono");
        texto("Déjalo conectado al cargador junto a una ventana. Escucha día y noche, con la pantalla apagada, y las aves que reconozca salen en el diario.");

        LinearLayout t = tarjeta();
        subtitulo(t, "Quiero sumarme");
        EditText nombre = new EditText(this);
        nombre.setHint("Nombre de tu estación (2 a 10 letras)");
        nombre.setHintTextColor(TENUE);
        nombre.setTextColor(CREMA);
        nombre.setSingleLine(true);
        nombre.setText(nombreEscrito);
        nombre.setFilters(new InputFilter[] { new InputFilter.LengthFilter(10) });
        t.addView(nombre, ancho(8));

        gpsBoton = boton(t, punto == null ? "Usar mi ubicación (GPS)" : "Volver a leer el GPS", false, v -> pedirGps());
        gpsTxt = nota(t, "Para saber de qué zona son tus aves. El diario muestra solo la zona, a ~1 km; nunca tu dirección.");
        if (buscando) mostrarBuscando(); else if (punto != null) mostrarPunto();

        CheckBox ok = new CheckBox(this);
        ok.setText("Acepto que este teléfono grabe el sonido de alrededor y lo mande al diario para buscar aves. Las voces se descartan y el audio se borra a más tardar en 14 días. Avisaré a quienes viven conmigo.");
        ok.setTextColor(CREMA);
        ok.setTextSize(14);
        ok.setChecked(acepto);
        ok.setOnCheckedChangeListener((v, x) -> { acepto = x; revisarEnviar(); });
        t.addView(ok, ancho(12));

        enviar = boton(t, "Enviar solicitud", true, v -> enviarSolicitud());
        mensaje = nota(t, "");
        mensaje.setTextColor(ROJO);
        nombre.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void afterTextChanged(android.text.Editable s) { nombreEscrito = s.toString().trim(); revisarEnviar(); }
        });
        revisarEnviar();

        boton("Ya tengo invitación", false, v -> pedirInvitacion());
    }

    private void revisarEnviar() {
        if (enviar == null) return;
        boolean listo = !enviando && acepto && punto != null && nombreEscrito.length() >= 2;
        enviar.setEnabled(listo);
        enviar.setAlpha(listo ? 1f : .45f);
    }

    private void pedirGps() {
        if (!tiene(Manifest.permission.ACCESS_FINE_LOCATION)) {
            requestPermissions(new String[] { Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION }, PIDE_GPS);
            return;
        }
        leerGps();
    }

    private void leerGps() {
        if (!Gps.encendido(this)) {
            new AlertDialog.Builder(this).setTitle("La ubicación está apagada").setMessage("Enciéndela en los ajustes y vuelve aquí.")
                .setPositiveButton("Abrir ajustes", (d, w) -> abrir(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)))
                .setNegativeButton("Ahora no", null).show();
            return;
        }
        if (gps != null) gps.cancelar();
        buscando = true;
        mostrarBuscando();
        gps = Gps.pedir(this, Looper.getMainLooper(), 60_000, l -> {
            buscando = false;
            if (l != null && l.getAccuracy() <= 5000) punto = l;
            if (gpsBoton == null || isDestroyed()) return;
            gpsBoton.setEnabled(true);
            if (l == null || l.getAccuracy() > 5000) {
                gpsTxt.setTextColor(ROJO);
                gpsTxt.setText("No encontré tu ubicación. Acércate a una ventana o sal un momento y vuelve a intentarlo.");
            } else mostrarPunto();
            revisarEnviar();
        });
    }

    // al cerrar la pregunta del permiso, onResume vuelve a dibujar la pantalla: el estado no puede vivir solo en ella
    private void mostrarBuscando() {
        gpsBoton.setEnabled(false);
        gpsTxt.setTextColor(TENUE);
        gpsTxt.setText("Buscando señal del GPS… puede tardar hasta un minuto. Cerca de una ventana es más rápido.");
    }

    private void mostrarPunto() {
        gpsTxt.setTextColor(VERDE);
        gpsTxt.setText(String.format(Locale.US, "✓ Ubicación lista (%.2f, %.2f)", punto.getLatitude(), punto.getLongitude()));
    }

    private void enviarSolicitud() {
        enviando = true;
        revisarEnviar();
        mensaje.setText("");
        // la clave se guarda antes de enviarla: si se corta la conexión, al repetir es la misma solicitud
        if (aj.clave().isEmpty()) aj.clave(Ajustes.claveNueva());
        String clave = aj.clave();
        JSONObject d = new JSONObject();
        try {
            boolean falsa = Build.VERSION.SDK_INT >= 31 ? punto.isMock() : punto.isFromMockProvider();
            d.put("nombre", nombreEscrito).put("precision", (double) punto.getAccuracy()).put("simulada", falsa)
                .put("lat", Math.round(punto.getLatitude() * 100) / 100.0).put("lon", Math.round(punto.getLongitude() * 100) / 100.0)
                .put("modelo", Build.MANUFACTURER + " " + Build.MODEL);
        } catch (JSONException e) { throw new IllegalStateException(e); }
        new Thread(() -> {
            String error = null;
            try {
                Api.Respuesta r = Api.pedir("POST", "/api/solicitud", clave, d);
                if (r.ok()) {
                    aj.estacion(r.datos.optString("id"), r.datos.optString("nombre", nombreEscrito));
                    aj.ubicacion(Gps.texto(punto));
                    aj.estado(r.datos.optString("estado", Ajustes.PENDIENTE));
                    Vigia.programar(this);
                } else error = r.error();
            } catch (IOException e) { error = "sin conexión con el diario: revisa tu internet"; }
            String x = error;
            runOnUiThread(() -> {
                enviando = false;
                if (x == null) {
                    pintar();
                    if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[] { Manifest.permission.POST_NOTIFICATIONS }, 0);  // para avisarle
                } else {
                    if (mensaje != null) mensaje.setText("No se pudo enviar: " + x + ".");
                    revisarEnviar();
                }
            });
        }).start();
    }

    private void pedirInvitacion() {
        EditText e = new EditText(this);
        e.setHint("Pega aquí tu enlace de invitación");
        e.setMinLines(2);
        new AlertDialog.Builder(this).setTitle("Tu invitación").setView(e).setNegativeButton("Cancelar", null)
            .setPositiveButton("Entrar", (d, w) -> {
                Matcher m = CLAVE.matcher(e.getText());
                if (m.find()) entrar(m.group()); else decir("Ese enlace no tiene una invitación. Cópialo completo.");
            }).show();
    }

    private void entrar(String clave) {
        new Thread(() -> {
            String error = null;
            try {
                Api.Respuesta r = Api.pedir("GET", "/api/invitada", clave, null);
                if (r.ok()) {
                    aj.clave(clave);
                    aj.estacion(r.datos.optString("id"), r.datos.optString("nombre"));
                    aj.estado(Ajustes.APROBADA);
                } else error = r.codigo == 401 ? "Esa invitación ya no sirve: pide un enlace nuevo." : "No se pudo entrar: " + r.error() + ".";
            } catch (IOException e) { error = "Sin conexión con el diario: revisa tu internet."; }
            String x = error;
            runOnUiThread(() -> { if (x == null) pintar(); else decir(x); });
        }).start();
    }

    // ------------------------------------------------------------------ esperar
    private void pantallaEspera() {
        titulo("Solicitud enviada");
        texto("«" + aj.nombre() + "» espera aprobación. Te avisamos aquí mismo; puedes cerrar la app. Todavía no se graba nada.");
        boton("Revisar ahora", true, v -> consultar());
        boton("Ya tengo invitación", false, v -> pedirInvitacion());
    }

    private void consultar() {
        if (consultando) return;
        consultando = true;
        String antes = aj.estado();
        if (antes.isEmpty()) { consultando = false; return; }
        new Thread(() -> {
            try { Vigia.consultar(aj); } catch (IOException e) { }  // se vuelve a preguntar solo
            runOnUiThread(() -> {
                consultando = false;
                if (!antes.equals(aj.estado()) && !isDestroyed()) { Avisos.quitar(this); pintar(); }
            });
        }).start();
    }

    // ------------------------------------------------------------------ escuchar
    private void pantallaEscuchar() {
        titulo("«" + aj.nombre() + "»");
        LinearLayout t = tarjeta();
        estadoTxt = subtitulo(t, "");
        detalleTxt = nota(t, "");
        nivel = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        nivel.setMax(100);
        t.addView(nivel, ancho(10));
        datosTxt = nota(t, "");
        if (aj.activa()) boton(t, "Detener", false, v -> { startService(new Intent(this, Servicio.class).setAction(Servicio.PARAR)); h.postDelayed(this::pintar, 400); });
        else boton(t, "Empezar a escuchar", true, v -> empezar());

        LinearLayout a = tarjeta();
        subtitulo(a, "Para que no se detenga");
        boolean libre = getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName());
        if (libre) nota(a, "✓ Android no la va a pausar por ahorro de batería.").setTextColor(VERDE);
        else boton(a, "Quitar el ahorro de batería", true, v -> abrir(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName()))));
        String marca = Build.MANUFACTURER.toLowerCase(Locale.ROOT);
        if (marca.contains("xiaomi") || marca.contains("redmi") || marca.contains("poco")) {
            nota(a, "En Xiaomi activa también el «Inicio automático» y, en las apps recientes, mantén presionada esta app y toca el candado.");
            boton(a, "Abrir Inicio automático", false, v -> {
                try {
                    startActivity(new Intent().setComponent(new ComponentName("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity")));
                } catch (RuntimeException e) { ajustesApp(); }
            });
        } else {
            nota(a, "Si tu teléfono tiene su propio ahorro de batería, déjala «sin restricciones».");
            boton(a, "Ajustes de la app", false, v -> ajustesApp());
        }
        Switch w = new Switch(this);
        w.setText("Subir solo con Wi-Fi (son unos 700 MB al día)");
        w.setTextColor(CREMA);
        w.setTextSize(15);
        w.setChecked(aj.soloWifi());
        w.setOnCheckedChangeListener((v, x) -> aj.soloWifi(x));
        a.addView(w, ancho(12));

        if (!aj.id().isEmpty()) boton("Ver mi página", false, v -> abrir(new Intent(Intent.ACTION_VIEW, Uri.parse(Config.SITIO + "/estacion/" + aj.id() + "/"))));
        refrescar();
    }

    private void refrescar() {
        if (!Ajustes.APROBADA.equals(aj.estado())) { pintar(); return; }  // la dieron de baja con la app abierta
        boolean on = aj.activa() && Servicio.vivo;
        estadoTxt.setText(!on ? "● Detenida" : Servicio.silencio ? "● El micrófono no da sonido" : "● Escuchando");
        estadoTxt.setTextColor(!on ? TENUE : Servicio.silencio ? AMBAR : VERDE);
        detalleTxt.setText(!on ? "Toca «Empezar a escuchar» y déjala junto a la ventana."
            : Servicio.silencio ? "Revisa que ninguna otra app use el micrófono." : "Ya puedes apagar la pantalla.");
        int db = Servicio.pico > 0 ? (int) Math.round(20 * Math.log10(Servicio.pico / 32768.0)) : -60;
        nivel.setProgress(on ? Math.max(2, Math.min(100, (db + 60) * 100 / 60)) : 0);
        int n = Cola.bloques(this).length;
        datosTxt.setText("Subidos: " + Servicio.subidos + " · Por subir: " + n
            + (n > 0 && !Servicio.red.isEmpty() ? "\n" + Servicio.red : Servicio.subiendo ? "\nSubiendo…" : ""));
    }

    private void empezar() {
        java.util.ArrayList<String> faltan = new java.util.ArrayList<>();
        if (!tiene(Manifest.permission.RECORD_AUDIO)) faltan.add(Manifest.permission.RECORD_AUDIO);
        if (!Gps.permiso(this)) { faltan.add(Manifest.permission.ACCESS_FINE_LOCATION); faltan.add(Manifest.permission.ACCESS_COARSE_LOCATION); }
        if (Build.VERSION.SDK_INT >= 33 && !tiene(Manifest.permission.POST_NOTIFICATIONS)) faltan.add(Manifest.permission.POST_NOTIFICATIONS);
        if (faltan.isEmpty()) { aj.activa(true); escuchar(); pintar(); }
        else requestPermissions(faltan.toArray(new String[0]), PIDE_ESCUCHAR);
    }

    private void escuchar() {
        try { Servicio.iniciar(this); Avisos.quitar(this); } catch (RuntimeException e) { decir("Android no dejó empezar a escuchar. Cierra la app y ábrela otra vez."); }
    }

    @Override public void onRequestPermissionsResult(int que, String[] p, int[] r) {
        if (que == PIDE_GPS) {
            if (Gps.permiso(this)) leerGps();
            else sinPermiso("La ubicación hace falta para saber de qué zona son tus aves.");
        } else if (que == PIDE_ESCUCHAR) {
            // sin ubicación o sin notificaciones igual puede escuchar; sin micrófono, no
            if (tiene(Manifest.permission.RECORD_AUDIO)) { aj.activa(true); escuchar(); pintar(); }
            else sinPermiso("Sin el micrófono no puede escuchar aves.");
        }
    }

    private void sinPermiso(String porque) {
        new AlertDialog.Builder(this).setTitle("Falta un permiso").setMessage(porque + " Si Android ya no lo pregunta, actívalo en Ajustes → Permisos.")
            .setPositiveButton("Abrir ajustes", (d, w) -> ajustesApp()).setNegativeButton("Ahora no", null).show();
    }

    // ------------------------------------------------------------------ piezas
    private boolean tiene(String permiso) { return checkSelfPermission(permiso) == PackageManager.PERMISSION_GRANTED; }
    private void ajustesApp() { abrir(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))); }
    private void abrir(Intent i) { try { startActivity(i); } catch (RuntimeException e) { decir("Este teléfono no tiene esa pantalla."); } }
    private void decir(String t) { if (!isFinishing()) new AlertDialog.Builder(this).setMessage(t).setPositiveButton("Entendido", null).show(); }
    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private LinearLayout.LayoutParams ancho(int arriba) {
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        l.topMargin = dp(arriba);
        return l;
    }

    private TextView linea(ViewGroup en, String t, int tam, int color, boolean fuerte, int arriba) {
        TextView v = new TextView(this);
        v.setText(t);
        v.setTextSize(tam);
        v.setTextColor(color);
        if (fuerte) v.setTypeface(Typeface.DEFAULT_BOLD);
        en.addView(v, ancho(arriba));
        return v;
    }

    private void titulo(String t) { linea(caja, t, 26, CREMA, true, 14); }
    private void texto(String t) { linea(caja, t, 16, TENUE, false, 8); }
    private TextView subtitulo(ViewGroup en, String t) { return linea(en, t, 18, CREMA, true, 0); }
    private TextView nota(ViewGroup en, String t) { return linea(en, t, 14, TENUE, false, 8); }

    private static GradientDrawable forma(int color, float radio, int borde) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(radio);
        if (borde != 0) g.setStroke(2, borde);
        return g;
    }

    private LinearLayout tarjeta() {
        LinearLayout t = new LinearLayout(this);
        t.setOrientation(LinearLayout.VERTICAL);
        t.setPadding(dp(18), dp(18), dp(18), dp(18));
        t.setBackground(forma(TARJETA, dp(18), 0));
        caja.addView(t, ancho(18));
        return t;
    }

    private Button boton(String t, boolean fuerte, View.OnClickListener f) { return boton(caja, t, fuerte, f); }

    private Button boton(ViewGroup en, String t, boolean fuerte, View.OnClickListener f) {
        Button b = new Button(this);
        b.setText(t);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setGravity(Gravity.CENTER);
        b.setTextColor(fuerte ? FONDO : CREMA);
        b.setBackground(forma(fuerte ? VERDE : Color.TRANSPARENT, dp(26), fuerte ? 0 : 0xFF4A5346));
        b.setStateListAnimator(null);
        b.setOnClickListener(f);
        LinearLayout.LayoutParams l = ancho(12);
        l.height = dp(52);
        en.addView(b, l);
        return b;
    }
}
