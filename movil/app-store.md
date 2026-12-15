# Ficha de Usmea en App Store Connect

Textos para copiar y pegar en App Store Connect. Entre paréntesis, el límite de Apple.
No pongas aquí la contraseña de la cuenta de prueba: este fichero está en GitHub.

## Información de la app

- **Nombre** (30): Usmea
- **Subtítulo** (30): Husmea dónde comer
- **Categoría principal:** Comida y bebida
- **Categoría secundaria:** Redes sociales
- **Identificador del paquete:** com.usmea.app
- **SKU:** usmea-ios
- **URL de la política de privacidad:** https://adrianramos13.github.io/restAIrantes/privacidad
- **URL de soporte:** https://adrianramos13.github.io/restAIrantes/soporte

## Texto promocional (170)

Encuentra restaurantes a tu gusto donde tú quieras: elige zona, cocina, precio y tiempo, y Usmea te enseña los que encajan contigo, con el plato que mejor valoran.

## Descripción (4000)

¿Qué te apetece y dónde? Elige la zona, el tipo de cocina, tu presupuesto y cuánto tiempo tienes, y Usmea te enseña los restaurantes que encajan contigo, del mejor al peor.

COMER HOY
Escribe una calle o un barrio (o usa tu ubicación), di cuánto quieres andar o conducir y qué te apetece: cocina, precio o un plato concreto («quiero croquetas»). Usmea busca entre miles de restaurantes ya analizados y te da solo los que cumplen todo, en lista o en el mapa, con lo que más se recomienda de cada uno.

RESTAURANTES A TU GUSTO
Usmea lee las reseñas por ti: de cada sitio sabes su tipo de cocina, su precio, su nota y los platos que más elogia la gente. Con Food match, desliza restaurantes que aún no conoces y Usmea aprende lo que te gusta.

TUS SITIOS, ORDENADOS
Guarda los restaurantes que te gustan en tu lista y en tu Eatlist los que quieres probar, y marca los que ya has visitado con tus estrellas y un comentario. Si ya tienes una lista en Google Maps, puedes traerla con su enlace.

DESCUBRE SITIOS NUEVOS
Explora cualquier zona en el mapa, mira «Lo mejor de la semana» según lo que valora la gente y pide el análisis de los sitios que te llamen la atención.

CON TUS AMIGOS
Añade a tus amigos por su @usuario, mira dónde han ido y qué les ha parecido, descubrid los restaurantes que tenéis en común y apuntad juntos las comidas que compartís. Usmea también te sugiere gente con la que salir a cenar.

TU PRIVACIDAD
Tu correo no lo ve nadie y tu ubicación no se guarda. Sin anuncios y sin rastreo. Puedes borrar tu cuenta y todos tus datos desde Ajustes.

## Palabras clave (100, separadas por comas, sin espacios después de la coma)

restaurantes,comer,cenar,cerca,cocina,amigos,reseñas,madrid,recomendaciones,tapas,brunch

## Novedades de esta versión

Primera versión de Usmea.

## Información para la revisión de Apple

- **Iniciar sesión necesario:** sí
- **Usuario:** el correo de la cuenta de prueba «Prueba apple»
- **Contraseña:** la de esa cuenta (escríbela solo en App Store Connect)
- **Contacto:** tu nombre, tu teléfono y usmeaapp@gmail.com
- **Notas:**

```
Usmea recommends restaurants that match the user's tastes (cuisine, price, dish) in the area they choose.

The demo account already has a list of restaurants, a friend (@amigoprueba1), visits and an Eatlist, so every screen shows content.

- "Comer hoy" (second tab): tap the location button or type an address (e.g. "Puerta del Sol"), then "Buscar restaurantes".
- Restaurant detail: tap any restaurant. "Ya he ido" lets you rate it; "Ver reseñas" shows other users' reviews.
- Friends: Perfil → Amigos. Their profile shows their visits and restaurants in common.
- Report and block (Guideline 1.2): on any review tap "•••", or on a user's profile tap "Denunciar o bloquear". Blocked users are listed in Ajustes → Usuarios bloqueados. Reports reach the developer by email every day and are reviewed daily.
- Account deletion (Guideline 5.1.1(v)): Ajustes → Borrar mi cuenta.
- Location is only used while searching, to compute walking/driving time, and is never stored.
- New restaurants requested by users are analysed by our server; this can take a few minutes, so the demo account already contains analysed restaurants.

The app is in Spanish.
```

## Privacidad de la app (App Store Connect → Privacidad de la app)

- **¿Recopilas datos?** Sí.
- **¿Rastreo (tracking)?** No, en todo.

| Tipo de dato | ¿Vinculado al usuario? | Uso | ¿Rastreo? |
|---|---|---|---|
| Información de contacto → Correo electrónico | Sí | Funcionalidad de la app | No |
| Información de contacto → Nombre | Sí | Funcionalidad de la app | No |
| Contenido del usuario → Fotos o vídeos (foto de perfil) | Sí | Funcionalidad de la app | No |
| Contenido del usuario → Otro contenido (estrellas, comentarios, lista, denuncias) | Sí | Funcionalidad de la app | No |
| Ubicación → Ubicación aproximada («De dónde eres») | Sí | Funcionalidad de la app | No |
| Identificadores → ID de usuario | Sí | Funcionalidad de la app | No |

Lo que **no** se marca:
- **Ubicación precisa:** la ubicación actual se usa solo para la búsqueda y no se guarda. Apple no la cuenta como recopilada si se usa en el momento y no se conserva.
- **Datos de uso y diagnóstico:** no hay analítica.
- **Historial de búsqueda:** no se guarda.

## Clasificación por edades

Responde con la verdad al cuestionario. Lo que tiene Usmea:
- **Contenido generado por los usuarios:** sí (comentarios en las reseñas), con denunciar y bloquear.
- **Mensajes o chat entre usuarios:** no.
- **Violencia, sexo, apuestas, alcohol como tema, etc.:** no. Hay bares y vinotecas en las listas, pero la app no trata sobre el alcohol.
- **Navegador web sin restringir:** no.

La edad final la calcula Apple. La política de privacidad dice «no está pensada para menores de 14 años»: si sale una edad menor, no pasa nada.

## Capturas de pantalla

- Listas en `marketing/capturas-app-store/` a 1179 × 2556 (tamaño que acepta Apple), de 3 a 10. Apple las adapta a los demás tamaños.
- Como la app solo es para iPhone, no hacen falta capturas de iPad.
- Orden propuesto (primero lo de gustos y zona):
  1. `6_mapa.png`: Comer hoy en el mapa, con la zona y los filtros arriba
  2. `1_inicio.png`: Inicio con la idea del día
  3. `2_ficha.png`: ficha de un restaurante
  4. `3_food_match.png`: Food match
  5. `4_buscar.png`: Descubrir (rehacerla sin el restaurante repetido)
  6. `5_amigos.png`: mejor cambiarla por una pantalla completa (Perfil o Diario)
