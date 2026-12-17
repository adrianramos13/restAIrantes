# Usmea · Plan de lanzamiento con 0 €

## La idea central

Con 0 € no puedes comprar atención: la tienes que **ganar** con tres cosas que ya tienes y que no cuestan dinero:

1. **Tu red** (amigos, familia, compañeros) → los primeros 50 usuarios.
2. **El contenido** (vídeos cortos con la mascota y datos reales de la app) → los siguientes cientos.
3. **La propia app** (amigos, perfil compartible, «Te recomendamos ir a cenar con») → cada usuario trae a otro.

## La limitación que manda: el análisis

Cada lista nueva se analiza en **tu PC** (Google Maps con tu sesión, a un ritmo que no levante sospechas). Si un vídeo se hace viral y entran 2.000 personas con 300 sitios cada una, la cola tardará días y se irán.

Por eso el lanzamiento es **por oleadas** («acceso anticipado»). Además, la escasez vende:
- Oleada 1: 50 personas (tu círculo).
- Oleada 2: 200 (lista de espera, primeros de redes).
- Oleada 3: abierto en la App Store.

Mira la cola (`origen/procesador.log` y la pestaña Análisis del panel) antes de abrir cada oleada.

## Fases

### Fase 0 · Ya, mientras Apple aprueba (1-2 semanas)

| Acción | Por qué | Tiempo |
|---|---|---|
| Crear **@usmeaapp** en Instagram y TikTok (con usmeaapp@gmail.com) | Reservar el nombre y empezar a acumular seguidores antes de tener la app | 30 min |
| Fijar 3 publicaciones: quién es Pimentón, el problema («¿dónde cenamos?»), «llega pronto» | Que quien llegue entienda de qué va en 5 segundos | 2 h |
| **Lista de espera** con un Google Forms gratis (correo + «¿cuántos sitios tienes guardados?») | Saber cuánta gente hay y avisarla por oleadas | 20 min |
| Enlace de la lista de espera en la biografía y en la web (GitHub Pages) | Un solo sitio al que mandar a todos | 10 min |
| Publicar **3 vídeos por semana** (guiones en `3_contenido.md`) | El algoritmo premia la constancia, no el presupuesto | 3 h/semana |

### Fase 1 · Beta con TestFlight (en cuanto Apple apruebe)

TestFlight permite hasta **10.000 probadores gratis** con un enlace público, antes de pasar la revisión de la App Store (el enlace público pasa una revisión más ligera):
- Manda el enlace a la **oleada 1** (tu círculo) con el mensaje de `3_contenido.md`.
- Pídeles **una cosa concreta**: que peguen su lista y que te digan en qué se atascan.
- Los que tengan Android pueden usar la web (Streamlit) mientras tanto.
- Objetivo: 50 personas con su lista cargada y **amigos entre ellos** (la app sin amigos es la mitad de buena).

### Fase 2 · Lanzamiento en la App Store (semana 1)

| Día | Acción |
|---|---|
| L | Vídeo «Ya está aquí» + historia con el enlace. Mensaje a la lista de espera (oleada 2). |
| M | Post en **r/madrid** contando la historia en primera persona («He hecho una app para decidir dónde cenar con tu lista de Google Maps»). Lee antes sus normas sobre autopromoción. |
| X | Escribir a **3 medios locales** (ver abajo) con la nota de `3_contenido.md`. |
| J | Vídeo «Lo que más ha guardado la gente esta semana» (datos reales, sin nombres). |
| V | «¿Dónde cenamos hoy?»: historia de Instagram con encuesta y respuesta usando la app. |
| S-D | Responder a **todos** los comentarios y mensajes. Pedir valoraciones en la App Store a los que estén contentos. |

### Fase 3 · Crecer sin pagar (meses 1-3)

- **Serie fija «Lo mejor de la semana»** (cada lunes): el ranking que ya calcula la app, contado en un vídeo de 20 s. Es contenido gratis, real y que se repite.
- **Micro-creadores de comida de Madrid** (1.000-20.000 seguidores): no les pagues; ofréceles algo que quieran. Por ejemplo, su perfil de Usmea con sus sitios para que lo compartan con sus seguidores («mira mi lista en Usmea»). Escribe a 5 por semana.
- **Restaurantes pequeños** que aparecen bien valorados: un mensaje de «estáis en lo mejor de la semana de Usmea». Muchos lo compartirán en sus historias gratis.
- **Universidades y grupos de WhatsApp o Telegram** de pisos compartidos y Erasmus de Madrid: el problema de «¿dónde cenamos?» es diario ahí.
- **ASO** (posicionamiento en la App Store): mira cada 2 semanas por qué palabras te encuentran y ajusta las palabras clave.

## Lo que haría yo dentro de la app (gratis y multiplica todo)

| Idea | Por qué | Esfuerzo |
|---|---|---|
| Al registrarte, **«Invita a tu grupo de cenas»** con el enlace de tu perfil | Usmea es mejor con amigos: cada usuario trae a 2-3 | Bajo (ya existe compartir perfil) |
| **«Comparte esta ficha»** desde un restaurante, con un enlace bonito | Es lo que la gente ya hace con Google Maps, pero con tu marca | Medio |
| Tras guardar una visita con 5 estrellas, **pedir valoración en la App Store** (expo-store-review) | Las valoraciones son el mejor ASO gratis | Bajo |
| **Imagen para historias**: «Mi top 3 del mes en Usmea» | Contenido que el usuario publica por ti | Medio |

Dime cuáles quieres y las preparo.

## Medios locales a los que escribir (gratis)

Secretos de Madrid, Madrid Diferente, Time Out Madrid, Madridiario, la sección de Madrid de El País, 20minutos y Telemadrid, además de blogs de comida de Madrid. El ángulo que funciona: **«un madrileño crea una app para acabar con el "¿dónde comemos?"»** (historia personal + problema que todos tienen).

## Qué medir (cada lunes, 10 minutos, en el panel)

| Métrica | Objetivo mes 1 | Por qué |
|---|---|---|
| Cuentas creadas | 300 | Alcance |
| % que **pega su lista** | > 50 % | Sin lista no hay valor: si es bajo, el problema está en el registro |
| % con **al menos 1 amigo** | > 30 % | Es lo que hace volver |
| Visitas guardadas por semana | Que crezca | Uso real, no solo curiosidad |
| Cola de análisis | < 1 día | Si sube, frena las oleadas |

## Lo que NO haría (aunque sea gratis)

- Spam en grupos o comentarios de otros («descárgate mi app»): quema la marca y te bloquean.
- Comprar seguidores o reseñas: Apple puede retirarte la app.
- Abrir a todo el mundo el primer día: la cola de análisis no lo aguanta.
- Hacer contenido en 5 redes: elige **TikTok + Instagram Reels** (el mismo vídeo sirve para las dos) y nada más.

## Costes ocultos que no son de marketing

- **Cloud Run:** con 0 instancias mínimas es gratis, pero la primera apertura tarda unos segundos. Con muchos usuarios a la vez, quizá quieras 1 instancia mínima (unos pocos euros al mes).
- **Supabase gratis:** 500 MB de base de datos y unos 50.000 usuarios activos al mes. Sobra para el primer año.
- **Correos con Gmail:** unos 500 al día. Si una oleada mete a más de 300 personas en un día, algunos no recibirán el correo de confirmación. Por eso también conviene ir por oleadas.
