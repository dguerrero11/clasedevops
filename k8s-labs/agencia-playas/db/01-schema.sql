-- Esquema y datos de la agencia "Playas de México".
--
-- Postgres ejecuta todo lo que encuentre en /docker-entrypoint-initdb.d/ la
-- PRIMERA vez que arranca con un directorio de datos vacío. Si el PVC ya
-- tiene datos, este archivo NO se vuelve a correr: ese detalle es el ejercicio
-- 4 del lab.

CREATE TABLE IF NOT EXISTS destinos (
    id                SERIAL PRIMARY KEY,
    nombre            TEXT    NOT NULL,
    estado            TEXT    NOT NULL,
    oceano            TEXT    NOT NULL,
    precio_noche_mxn  INTEGER NOT NULL CHECK (precio_noche_mxn > 0),
    noches_minimas    INTEGER NOT NULL DEFAULT 2,
    descripcion       TEXT    NOT NULL,
    activo            BOOLEAN NOT NULL DEFAULT true
);

INSERT INTO destinos (nombre, estado, oceano, precio_noche_mxn, noches_minimas, descripcion) VALUES
  ('Puerto Escondido', 'Oaxaca',          'Pacífico',           1450, 3, 'Zicatela para el surf y Carrizalillo para nadar. Ambiente tranquilo y comida de mercado.'),
  ('Mazatlán',         'Sinaloa',         'Pacífico',            980, 2, 'Malecón de 21 kilómetros, centro histórico restaurado y los mejores aguachiles del norte.'),
  ('Sayulita',         'Nayarit',         'Pacífico',           1780, 2, 'Pueblo de olas suaves, ideal para aprender a surfear. Calles de banderines y mercado artesanal.'),
  ('Huatulco',         'Oaxaca',          'Pacífico',           1620, 3, 'Nueve bahías y 36 playas, muchas solo alcanzables en lancha. Certificaciones ambientales.'),
  ('Zihuatanejo',      'Guerrero',        'Pacífico',           1340, 2, 'Bahía de pescadores con Playa La Ropa. Atardeceres sin multitudes.'),
  ('Isla Holbox',      'Quintana Roo',    'Caribe',             2150, 3, 'Sin autos, calles de arena. Bioluminiscencia en temporada y tiburón ballena en verano.'),
  ('Tulum',            'Quintana Roo',    'Caribe',             2890, 3, 'Ruinas mayas sobre un acantilado frente al mar y cenotes tierra adentro.'),
  ('Akumal',           'Quintana Roo',    'Caribe',             1920, 2, 'Bahía de pastos marinos donde las tortugas verdes se alimentan todo el año.'),
  ('Playa del Carmen', 'Quintana Roo',    'Caribe',             1690, 2, 'Quinta Avenida, ferry a Cozumel y arrecife a veinte minutos de la orilla.'),
  ('Cancún',           'Quintana Roo',    'Caribe',             2340, 3, 'Zona hotelera sobre una barra de arena blanca, con la laguna Nichupté del otro lado.'),
  ('Los Cabos',        'Baja California Sur', 'Golfo de California', 3250, 4, 'El Arco en Cabo San Lucas y el corredor hasta San José. Avistamiento de ballenas de diciembre a abril.'),
  ('Loreto',           'Baja California Sur', 'Golfo de California', 1560, 3, 'Islas del Parque Nacional Bahía de Loreto, kayak y la sierra de la Giganta de fondo.');

-- Vista que usa el ejercicio 3: el precio de un paquete de 7 noches.
CREATE OR REPLACE VIEW paquetes_semana AS
SELECT nombre,
       estado,
       precio_noche_mxn,
       precio_noche_mxn * 7 AS precio_semana_mxn
  FROM destinos
 WHERE activo = true
 ORDER BY precio_semana_mxn;
