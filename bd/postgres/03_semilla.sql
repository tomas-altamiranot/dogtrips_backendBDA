-- =============================================================================
-- DogTrips · 03_semilla.sql — paseadores iniciales.
-- Son los mismos 12 que la app sembraba en SQLite en el 2.o parcial. Ahora la
-- fuente de verdad es el servidor; la semilla del telefono queda solo como
-- respaldo sin conexion.
-- Colonias y coordenadas reales de Merida; personas inventadas.
-- =============================================================================

BEGIN;

TRUNCATE paseador RESTART IDENTITY CASCADE;

INSERT INTO paseador
    (nombre, zona, latitud, longitud, calificacion, paseos_hechos,
     tarifa_hora, experiencia_meses, verificado, habilidades)
VALUES
    ('Ana Sosa',          'Centro',               20.9690, -89.6210, 4.8, 142, 120, 36, true,  '["Primeros auxilios", "Maneja grupos"]'),
    ('Beto Marin',        'Garcia Gineres',       20.9741, -89.6253, 4.6,  98, 100, 24, true,  '["Maneja perros grandes"]'),
    ('Cecilia Paredes',   'Paseo de Montejo',     20.9880, -89.6190, 4.9, 210, 150, 54, true,  '["Maneja reactivos", "Primeros auxilios", "Adiestramiento basico"]'),
    ('David Loria',       'Altabrisa',            21.0180, -89.5680, 4.3,  41,  90, 10, false, '["Experiencia con cachorros"]'),
    ('Elena Rejon',       'Francisco de Montejo', 21.0330, -89.6480, 4.7, 167, 110, 42, true,  '["Maneja grupos", "Maneja perros grandes"]'),
    ('Fabian Correa',     'Las Americas',         21.0100, -89.6120, 4.5,  73,  95, 18, true,  '["Adiestramiento basico"]'),
    ('Gabriela Sansores', 'Chuburna',             21.0020, -89.6420, 5.0,  12, 130,  6, false, '["Experiencia con cachorros", "Primeros auxilios"]'),
    ('Hugo Peniche',      'Itzimna',              20.9940, -89.6060, 4.4, 129, 105, 30, true,  '["Maneja reactivos"]'),
    ('Irene Castillo',    'Cholul',               21.0470, -89.5560, 4.8,  88, 115, 27, true,  '["Maneja perros grandes", "Maneja grupos"]'),
    ('Javier Ancona',     'Temozon Norte',        21.0640, -89.6000, 4.2,  34,  85,  8, false, '[]'),
    ('Karla Mendoza',     'Mexico Norte',         20.9990, -89.6150, 4.9, 195, 140, 48, true,  '["Primeros auxilios", "Adiestramiento basico", "Maneja grupos"]'),
    ('Leonardo Vega',     'Benito Juarez Norte',  21.0090, -89.5970, 4.6, 112, 100, 33, true,  '["Maneja perros grandes"]');

COMMIT;
