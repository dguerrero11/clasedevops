"""API de la agencia de viajes "Playas de México".

Lee los destinos de PostgreSQL. Todo lo que necesita para conectarse viene
del entorno: el host y la base del ConfigMap, el usuario y la contraseña del
Secret. Nada está escrito en el código, que es justo lo que queremos mostrar.
"""
import os

import psycopg
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)

AGENCIA = os.environ.get("AGENCIA_NOMBRE", "Playas de México")
VERSION = os.environ.get("APP_VERSION", "sin-version")


def conexion():
    """Abre una conexión nueva por petición. Para la clase es suficiente:
    un pool entra en la conversación de la clase de observabilidad."""
    return psycopg.connect(
        host=os.environ["PGHOST"],
        port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        connect_timeout=5,
    )


def leer_destinos():
    with conexion() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT nombre, estado, oceano, precio_noche_mxn,
                   noches_minimas, descripcion
              FROM destinos
             WHERE activo = true
             ORDER BY precio_noche_mxn ASC
            """
        )
        columnas = [c.name for c in cur.description]
        return [dict(zip(columnas, fila)) for fila in cur.fetchall()]


@app.get("/ping")
def ping():
    """Liveness: responde sin tocar la base.

    A propósito NO consulta PostgreSQL. Si la liveness dependiera de la base,
    una caída de la base reiniciaría todos los pods de la API en bucle y
    tendríamos dos incidentes en vez de uno. Liveness responde "el proceso
    vive"; readiness responde "puedo atender tráfico". No son lo mismo.
    """
    return jsonify(estado="vivo", version=VERSION), 200


@app.get("/health")
def health():
    """Readiness real: si la base no responde, este pod no debe recibir tráfico."""
    try:
        with conexion() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return jsonify(estado="ok", base="arriba", version=VERSION), 200
    except Exception as exc:  # noqa: BLE001 - en clase queremos ver el motivo
        return jsonify(estado="degradado", base="no responde", error=str(exc)), 503


@app.get("/api/destinos")
def api_destinos():
    destinos = leer_destinos()
    return jsonify(
        agencia=AGENCIA,
        version=VERSION,
        total=len(destinos),
        destinos=destinos,
    )


PAGINA = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ agencia }} — Destinos</title>
  <style>
    :root { --bg:#0f1117; --panel:#161b26; --line:#272d3a;
            --text:#e6edf3; --muted:#8b949e; --turquesa:#39c5cf; --arena:#d8b36a; }
    * { box-sizing:border-box; margin:0; padding:0; }
    body { background:var(--bg); color:var(--text); min-height:100vh;
           font-family:'Segoe UI', system-ui, sans-serif; padding:0 0 48px; }
    header { padding:28px 24px; border-bottom:1px solid var(--line);
             background:linear-gradient(135deg,#10263a 0%,#0f1117 70%); }
    h1 { font-size:26px; letter-spacing:-.3px; }
    h1 span { color:var(--turquesa); }
    .sub { color:var(--muted); font-size:14px; margin-top:6px; }
    .chip { display:inline-block; margin-top:12px; padding:3px 10px; border-radius:999px;
            background:rgba(57,197,207,.14); color:var(--turquesa); font-size:12px;
            border:1px solid rgba(57,197,207,.35); }
    .envoltura { max-width:1080px; margin:0 auto; padding:0 24px; }
    .rejilla { display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr));
               gap:16px; margin-top:26px; }
    .destino { background:var(--panel); border:1px solid var(--line);
               border-radius:12px; padding:18px; border-top:3px solid var(--turquesa); }
    .destino.pacifico { border-top-color:var(--arena); }
    .destino h2 { font-size:17px; }
    .lugar { color:var(--muted); font-size:13px; margin-top:2px; }
    .precio { font-size:22px; font-weight:700; margin-top:12px; }
    .precio small { font-size:12px; color:var(--muted); font-weight:400; }
    .desc { color:var(--muted); font-size:13px; line-height:1.6; margin-top:10px; }
    .minimo { font-size:12px; color:var(--arena); margin-top:8px; }
    footer { max-width:1080px; margin:34px auto 0; padding:0 24px;
             color:var(--muted); font-size:12px; }
    code { background:#0b0e14; border:1px solid var(--line); border-radius:4px;
           padding:1px 5px; font-size:12px; }
    @media (max-width:600px) { .envoltura, header, footer { padding-left:16px; padding-right:16px; } }
  </style>
</head>
<body>
  <header>
    <div class="envoltura" style="padding:0">
      <h1>{{ agencia }} — <span>destinos de playa</span></h1>
      <p class="sub">{{ total }} destinos activos, leídos de PostgreSQL al cargar esta página.</p>
      <span class="chip">versión {{ version }}</span>
    </div>
  </header>
  <div class="envoltura">
    <div class="rejilla">
      {% for d in destinos %}
      <article class="destino {{ 'pacifico' if d.oceano != 'Caribe' else '' }}">
        <h2>{{ d.nombre }}</h2>
        <p class="lugar">{{ d.estado }} · {{ d.oceano }}</p>
        <p class="precio">${{ '{:,}'.format(d.precio_noche_mxn) }} <small>MXN / noche</small></p>
        <p class="minimo">Mínimo {{ d.noches_minimas }} noches</p>
        <p class="desc">{{ d.descripcion }}</p>
      </article>
      {% endfor %}
    </div>
  </div>
  <footer>
    Servido por el pod <code>{{ pod }}</code> · datos en vivo desde <code>{{ host }}</code> ·
    JSON en <code>/api/destinos</code> · salud en <code>/health</code>
  </footer>
</body>
</html>
"""


@app.get("/")
def portada():
    destinos = leer_destinos()
    return render_template_string(
        PAGINA,
        agencia=AGENCIA,
        version=VERSION,
        destinos=destinos,
        total=len(destinos),
        pod=os.environ.get("POD_NAME", "desconocido"),
        host=os.environ.get("PGHOST", "?"),
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
