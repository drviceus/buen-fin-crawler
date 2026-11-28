# BuenFin 0.3.4 — Fuentes federadas

## Operación sin Codex ni proveedores de pago

Usar buscar_lote con modo=descubrimiento, agregadores=true, tiendas incluyendo independiente y mercado explícito MX, JP o global en cada producto. La planificación devuelve fuentes_agregadas; las tareas de tipo senal_agregada se ejecutan mediante búsqueda web o modalidad gratuita confirmada de TinyFish. Incorporar resultados_web o fichas con incorporar_lote; las señales no son ofertas ni se verifican como si fueran páginas de vendedores. Abrir señales pertinentes y buscar la ficha comercial original. Registrar los enlaces originales bajo tareas de comercio o independiente. No autorizar crawlers, feeds ni compras por el hecho de encontrar un dominio.

## Catálogos API — activación pendiente

- Yahoo Japón: https://developer.yahoo.co.jp/webapi/shopping/v3/itemsearch.html ; registro https://developer.yahoo.co.jp/start/ ; Client ID propio, comprobar permiso y condiciones aplicables. Llavero macOS, cuenta buenfin, servicio BuenFin.YahooShopping.ClientID. Configuración lectura_autorizada: yahoo_shopping_api.
- Rakuten: https://webservice.rakuten.co.jp/guide/ ; documentación https://webservice.rakuten.co.jp/documentation/ichiba-item-search ; registrar aplicación propia y cumplir términos y atribución. Llavero, cuenta buenfin, servicios BuenFin.Rakuten.AppID y BuenFin.Rakuten.AccessKey. Configuración: rakuten_api.
- Mercado Libre: https://developers.mercadolibre.com.mx/es-mx-terminos-y-condiciones ; https://developers.mercadolibre.com.mx/devcenter/home ; solicitar confirmación de que el caso de uso de comparación privada está permitido antes de habilitar. El adaptador actual ml_api sólo lee fichas individuales con token autorizado; no implementa búsqueda general de todos los vendedores. No confundir documentación con acceso comercial concedido.

No utilizar credenciales de demostración de terceros ni pegarlas en ChatGPT. Guardar credenciales propias con Acceso a Llaveros en el Mac. Confirmar costo cero, permisos y condiciones antes de habilitar en .buen-fin-local/fuentes.json. Conservar las fuentes existentes; si no hay archivo, respetar los valores predeterminados de live_sources.allowed(). No realizar registros ni solicitudes pagadas automáticamente.

## Datos abiertos complementarios

Profeco: https://datos.profeco.gob.mx/index.php y https://qqp.profeco.gob.mx/historico . Los archivos CSV/XLSX ofrecen precios por fecha, producto y establecimiento; son datos de referencia, no stock de ecommerce. Ingestión masiva aún no implementada. No descargar bases completas sin necesidad.

## Medición

Contar señales distintas por agregador, fichas originales distintas, coincidencias verificadas, mejora de precio, tiempo y costo. Las cifras de cobertura publicadas por los agregadores no son resultados recuperados por BuenFin. No considerar como actuales fechas de ingestión cuando falta fecha de observación de la fuente.

No se ha concedido acceso automatizado a ningún agregador. El directorio de doce fuentes mexicanas y dos comparadores japoneses sólo genera consultas externas, no descarga RSS, catálogos ni API de terceros.
