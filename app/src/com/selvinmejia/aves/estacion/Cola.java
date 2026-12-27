package com.selvinmejia.aves.estacion;

import android.content.Context;
import java.io.File;
import java.util.Arrays;

/** Los bloques grabados que esperan subir. Cada archivo se llama "<bloque>@<ubicación>": así la ubicación de cuando se
 *  grabó viaja con él aunque la app se cierre. Los que se están grabando viven aparte, en "grabando". */
final class Cola {
    private static final int MAX = 200;  // ~33 h sin internet (~1 GB)
    private static final long LIBRE = 300L << 20;

    private Cola() {}

    static File carpeta(Context c, String n) {
        File f = new File(c.getFilesDir(), n);
        f.mkdirs();
        return f;
    }

    static File[] bloques(Context c) {
        File[] l = carpeta(c, "cola").listFiles();
        if (l == null) return new File[0];
        Arrays.sort(l, (a, b) -> a.getName().compareTo(b.getName()));  // el nombre es la hora: primero el más viejo
        return l;
    }

    static String nombre(File f) { return f.getName().split("@", 2)[0]; }

    static String ubicacion(File f) {
        String[] p = f.getName().split("@", 2);
        return p.length > 1 ? p[1] : "";
    }

    static void agregar(Context c, File grabado) {
        if (grabado.length() < 4000 || !grabado.renameTo(new File(carpeta(c, "cola"), grabado.getName()))) {
            grabado.delete();
            return;
        }
        File[] l = bloques(c);
        for (int i = 0; i < l.length - 1 && (l.length - i > MAX || c.getFilesDir().getUsableSpace() < LIBRE); i++) l[i].delete();
    }

    /** Si Android cerró la app a media grabación: un OGG cortado todavía se lee; un M4A sin cerrar, no. */
    static void rescatar(Context c) {
        File[] l = carpeta(c, "grabando").listFiles();
        if (l != null) for (File f : l) { if (nombre(f).endsWith(".ogg")) agregar(c, f); else f.delete(); }
    }
}
