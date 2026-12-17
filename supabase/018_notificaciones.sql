-- Notificaciones push de la app (Expo Push): el token de cada móvil y qué avisos se han mandado ya a cada usuario.
-- Supabase -> SQL Editor -> pega el contenido -> Run. Sin esta migración la app y la API siguen funcionando, solo
-- que sin notificaciones.

-- Un token por móvil (ExponentPushToken[...]). `visto_en` se actualiza cada vez que la app se abre: es lo que
-- dice cuánto lleva alguien sin entrar.
create table if not exists dispositivos (
    token       text primary key,
    usuario     text not null,                    -- correo, como en el resto de tablas
    plataforma  text,                             -- ios / android
    creado_en   timestamptz not null default now(),
    visto_en    timestamptz not null default now()
);
create index if not exists dispositivos_usuario on dispositivos (usuario);

-- Para no repetir: "config" (una vez), "inactivo" (una por cada racha sin entrar, clave = último día visto),
-- "semanal" (clave = año-semana).
create table if not exists avisos_enviados (
    usuario     text not null,
    tipo        text not null,
    clave       text not null,
    enviado_en  timestamptz not null default now(),
    primary key (usuario, tipo, clave)
);

-- Como las demás tablas: sin políticas, solo la clave de servicio (servidor) puede leer y escribir.
alter table dispositivos enable row level security;
alter table avisos_enviados enable row level security;
