-- Denunciar y bloquear (lo exige Apple a las apps donde la gente publica reseñas y comentarios).
-- bloqueos: quien bloquea deja de verse con el bloqueado en los dos sentidos (reseñas, Lo mejor de la semana,
-- buscar personas, «cenar con»), y se borran su amistad y sus invitaciones (datos.Supabase.bloquear).
-- denuncias: las revisa el creador en el panel (pestaña Denuncias) y le llegan en la alerta diaria por correo.
-- Ejecútalo UNA vez en Supabase: SQL Editor -> pega todo -> Run. Se puede volver a ejecutar sin problema.

create table if not exists bloqueos (
    id          bigint generated always as identity primary key,
    usuario     text not null,                 -- quien bloquea
    bloqueado   text not null,
    creado_en   timestamptz not null default now(),
    unique (usuario, bloqueado),
    check (usuario <> bloqueado)
);
create index if not exists bloqueos_bloqueado on bloqueos (bloqueado);

create table if not exists denuncias (
    id           bigint generated always as identity primary key,
    denunciante  text not null,
    denunciado   text not null,
    visita_id    bigint references visitas(id) on delete set null,   -- la reseña denunciada (si fue una reseña)
    contenido    text,                                              -- copia del comentario, por si luego lo cambia
    motivo       text not null check (motivo in ('spam', 'ofensivo', 'acoso', 'falso', 'otro')),
    detalle      text check (char_length(detalle) <= 500),
    revisada     boolean not null default false,                    -- la marcas tú desde Supabase al resolverla
    creado_en    timestamptz not null default now(),
    check (denunciante <> denunciado)
);
create index if not exists denuncias_pendientes on denuncias (creado_en desc) where not revisada;

-- Como las demás tablas: sin políticas, solo la clave de servicio (servidor) puede leer y escribir.
alter table bloqueos enable row level security;
alter table denuncias enable row level security;
