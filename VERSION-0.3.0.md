# BuenFin-Mac 0.3.0

## Actualización del Mac

La rama parte de `e2335ab` e incluye las dos correcciones de marca posteriores al checkout original `6eae173`. Usa la carpeta que ya figura en el comando MCP del túnel. Estos comandos actualizan por avance rápido y conservan el entorno virtual, el historial y los informes locales ignorados por Git.

```sh
cd "$HOME/BuenFin/buen-fin-crawler" &&
git fetch origin refs/heads/buenfin-0.3.0 &&
git merge --ff-only FETCH_HEAD &&
.venv/bin/python3 scripts/probar_mcp.py
```

Si el avance rápido falla, conserva las modificaciones y compara `git status --short --branch` y `git log --oneline --left-right HEAD...FETCH_HEAD`. El protocolo de prueba debe anunciar **0.3.0** y nueve herramientas. Para una instalación nueva, crea el entorno con `python3 -m venv .venv`, instala `.venv/bin/python3 -m pip install -r requirements.txt` y ejecuta `.venv/bin/python3 -m playwright install chromium` para el crawler histórico. La ampliación reutiliza las dependencias existentes. El comando stdio del túnel sigue siendo el intérprete de ese entorno seguido de la ruta absoluta a `scripts/buenfin_mcp.py`.

```sh
.venv/bin/python3 -m unittest discover -s tests -v
node tests/test_compare.cjs
.venv/bin/python3 scripts/probar_mcp.py --comercial
```

Si Node solo está instalado con ChatGPT en este Mac, usa `/Applications/ChatGPT.app/Contents/Resources/node tests/test_compare.cjs`. La comprobación comercial imprime enlaces, vendedor, precio, moneda, disponibilidad, origen de caché y consultas HTTP. Devuelve un código de error si una de las dos tiendas carece de evidencia vigente. El diagnóstico puede variar con la disponibilidad de red y las reglas de las tiendas.

## Comprobación en ChatGPT

1. En Chrome abre ChatGPT y elige **Chat**. Escribe `@BuenFin-Mac` y selecciona el complemento del menú. Pide «Ejecuta estado_buenfin y muestra version, architecture y receipt».
2. Comprueba que el recibo sea nuevo y que indique `0.3.0`, `local` y `arm64`. Si sigue en 0.2.0, espera a que terminen las llamadas y relanza **la misma instancia** del túnel desde su lanzador original. Comprueba la versión en otro chat. Mantén un solo cliente activo para ese identificador.
3. Si responde 0.3.0 pero solo aparecen las dos herramientas antiguas, abre la configuración del complemento existente y actualiza las herramientas cuando esa opción esté disponible. Si el espacio exige un propietario o administrador, esa persona debe actualizar el catálogo publicado. Comprueba en un chat nuevo que aparezca `planificar_busqueda`. [Ayuda de OpenAI](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).
4. Pide «Usa BuenFin-Mac. Busca la cartera XSTO en AKEENi y el SRPK87 en Seiko México. Verifica sus fichas y dame enlace, variante, precio, moneda, disponibilidad, fecha y gastos pendientes». Para una búsqueda exploratoria, pide «Planifica prendas de merino con cierre completo en inglés, español y japonés. Conserva los candidatos que aún carezcan de talla. Incorpora los enlaces que encuentres en Shop y evalúa después la talla S».

Durante el desarrollo, Chat normal devolvió un recibo del servidor instalado 0.2.0. La versión 0.3.0 se ejercitó contra comercios reales por stdio desde una copia separada en el mismo Mac. La prueba completa del nuevo catálogo en Chat normal requiere actualizar la copia del túnel.

## Operación y datos

| Herramienta | Entrada y resultado |
|---|---|
| `estado_buenfin` / `buscar_productos` | Contratos 0.2 compatibles. La búsqueda histórica Amazon MX requiere marca y modelo. |
| `planificar_busqueda` | Hasta 8 productos con descripción, categoría, características, marca, modelo, referencia o consultas alternativas. Devuelve observaciones locales y rutas por tienda. La referencia puede ser un SKU, ASIN, GTIN o EAN. |
| `buscar_lote` | Busca en SQLite y amplía con hasta seis consultas a fuentes habilitadas. Hasta tres fuentes independientes en paralelo. Expone consultas pendientes, tiempos, caché y fichas descubiertas. |
| `incorporar_fichas` | Hasta 100 enlaces con procedencia y datos públicos opcionales. Acepta promociones, fechas, moneda, vendedor, condición, variante y stock. Los datos externos entran pendientes. ChatGPT puede extraer características de una imagen y enviarlas como texto. |
| `verificar_fichas` | Hasta seis enlaces. Comprueba la oferta, el estado de acceso y, si se envía `producto`, su identidad y características. |
| `comparar_costos` | Compara IDs guardados. Admite costos por unidad en moneda de la oferta, cambio documentado con fecha, descuento confirmado y un escenario de cupón condicional. Los importes desconocidos dejan el total pendiente. |
| `historial_precios` / `metricas_buenfin` | Historial fechado por oferta, últimas búsquedas y rendimiento por fuente. |

Ejemplo de cálculo para una oferta en USD. Sustituye el identificador y los importes por datos del caso. El cambio es ilustrativo.

```json
{"ofertas":[{"id":"ID_DEVUELTO_POR_BUENFIN","costos":{"envio":5,"impuestos":0,"comision":2,"paquete":{"importe":10,"peso_unidad":1,"peso_total":4},"cupon_condicional":3,"condicion":"cupón aplicable a esa variante"}}],"cambios":{"USD":{"mxn_por_unidad":18,"fecha":"2026-11-28"}}}
```

Separa las alternativas regionales al evaluar la referencia exacta. La comprobación acredita lo publicado en esa ficha y momento. La autenticidad física, el costo de aduana y la posibilidad de entrega a un destino pueden requerir evidencia adicional. Un precio de artículo usado sigue siendo candidato salvo que la búsqueda requiera otra condición.

Los datos residen en `.buen-fin-local/catalogo.sqlite3` y el guardián existente en `.buen-fin-local/access.sqlite3`. El índice FTS5 de trigramas acelera búsquedas multilingües. SQLite sin ese módulo conserva una búsqueda por texto. El guardián comparte las pausas y presupuestos de la instalación anterior, con caché de descubrimiento de 15 minutos y de ficha de 10. Repetir una respuesta de caché conserva la fecha original. Las ofertas se separan por enlace e identidad de vendedor, variante y condición. Para importar un informe anterior ejecuta `.venv/bin/python3 scripts/import_legacy.py resultados.json`. El importador conserva las fechas disponibles y trata los informes como provisionales.

## Cobertura y acceso

El registro contiene 29 adaptadores de dominio. Varios comparten descubrimiento por índice y extracción de ofertas JSON-LD. Un adaptador de enlace acredita que el sistema reconoce la URL. La siguiente tabla indica qué mecanismos y verificaciones existen.

| Fuentes | Vía disponible y situación comprobada |
|---|---|
| AKEENi | API pública de productos WooCommerce. Descubrimiento y verificación real del modelo base XSTO. Los extras del configurador pueden cambiar el total. |
| Seiko México | Shopify Predictive Search para descubrimiento cuando responde. Ficha y Product Ajax API para precio, moneda y variante. SRPK87 verificado. Una prueba de búsqueda predictiva sufrió un error de red y activó la pausa. |
| Amazon MX, JP y EE. UU. | Adaptadores regionales que conservan ASIN y vendedor. MX conserva el crawler anterior. En el ensayo del túnel 0.2 aparecieron tintas compatibles con Canon. JP y EE. UU. quedan pendientes de verificación comercial. Creators API requiere elegibilidad en Associates. |
| Mercado Libre México | Importación de enlaces y lector oficial de `GET /items/MLM…` preparado. Requiere aprobación y token. Un identificador de catálogo por sí solo no identifica la oferta de un vendedor. El complemento oficial disponible en esta sesión ofreció documentación. |
| Liverpool, Walmart MX, Palacio de Hierro | Rutas de búsqueda y lectura HTML optativa. El informe previo sobre Palacio es evidencia histórica. Se encontró una variante FILA en el índice. |
| Coppel, Sears, Cyberpuerta, Costco | Adaptadores de enlaces y descubrimiento por índice. Verificación comercial pendiente. |
| Mercari Japón, Rakuten, Rakuma | Adaptadores de fichas. Mercari y Rakuma aceptaron enlaces reales externos de prendas usadas. Rakuten Ichiba requiere ID y clave de acceso para su API y excluye ciertos mercados C2C. |
| Yahoo Shopping, Auctions y Flea Market | Dominios separados. Un enlace real de Auctions entró como candidato. Yahoo Shopping ofrece una API registrada con Client ID. Auctions y Flea Market requieren su propia evidencia de disponibilidad. |
| Kakaku, Net Shinei, ZenMarket, Buyee | Descubrimiento por índice y reglas de enlaces. La consulta de Net Shinei devolvió 503. Precio de comparador, comisión del intermediario y precio del artículo se deben registrar por separado. |
| eBay y AliExpress | Adaptadores de enlaces y, para eBay, ruta de búsqueda. Browse API exige credenciales y acceso de producción. La integración de afiliados de AliExpress queda pendiente. |
| Canon México, Seiko internacional, Nordstrom, Shopify, comercios independientes | Importación y normalización de evidencia. Los dominios independientes se conservan como candidatos externos. Lectura local limitada a destinos registrados. |

Por defecto las nuevas lecturas de red usan AKEENi y Seiko México. Para seleccionar fuentes tras comprobar el acceso permitido, crea `.buen-fin-local/fuentes.json` con, por ejemplo, `{"lectura_autorizada":["akeeni","seiko_mx"]}`. La lista **sustituye** los valores predeterminados. Una lista vacía deja el motor nuevo en modo local. Las reglas robots, los códigos de acceso, los límites por fuente y las pausas siguen vigentes. Las rutas `site:` son instrucciones de descubrimiento externo. ChatGPT puede enviar los enlaces hallados por búsqueda web, Shop o TinyFish gratuito a `incorporar_fichas`. El servidor no aprovisiona cuentas ni compra créditos.

Cuando Mercado Libre apruebe el acceso, guarda el token vigente como contraseña genérica en Acceso a Llaveros, con nombre `BuenFin.MercadoLibre` y cuenta `buenfin`. Añade `ml_api` a `lectura_autorizada` y verifica una URL de publicación que identifique `MLM-…`. El lector admite ítems simples. La renovación OAuth y la comprobación de variaciones de ítem quedan pendientes. Nunca pegues un token en ChatGPT ni en el archivo JSON.

Referencias oficiales consultadas: [WooCommerce Store API](https://developer.woocommerce.com/docs/apis/store-api/resources-endpoints/products/), [Shopify Product API](https://shopify.dev/docs/api/ajax/reference/product), [Shopify Predictive Search](https://shopify.dev/docs/api/ajax/reference/predictive-search), [Mercado Libre](https://developers.mercadolibre.com.mx/en_us/en_us/product-identifiers/), [Amazon Creators API](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/onboarding), [eBay Browse](https://developer.ebay.com/develop/api/buy/browse_api), [Rakuten Ichiba](https://webservice.rakuten.co.jp/documentation/ichiba-item-search) y [Yahoo Shopping](https://developer.yahoo.co.jp/webapi/shopping/help/application.html).

## Arranque con launchd

El túnel instalado funciona en el momento de la auditoría. El cliente 0.0.21 admite `run --profile-file`. La ubicación estándar de perfiles en este Mac estaba vacía. Conserva el lanzador actual hasta disponer de un perfil YAML equivalente que invoque el mismo servidor stdio y cuya configuración local hayas comprobado. Un solo runtime debe controlar el túnel.

1. En Acceso a Llaveros, crea una contraseña genérica en el llavero de inicio de sesión con nombre `BuenFin.Tunnel`, cuenta `buenfin` y el valor de la credencial **existente** del túnel. El wrapper la proporciona como `CONTROL_PLANE_API_KEY`. El perfil debe referir esa variable. Las instalaciones con otro mecanismo de autenticación deben conservar su lanzador actual.
2. Introduce la ruta real de ese perfil cuando la solicite el siguiente bloque. Genera el plist y compruébalo antes de instalarlo.

```sh
cd "$HOME/BuenFin/buen-fin-crawler"
printf 'Ruta absoluta del perfil YAML existente: '
IFS= read -r BUENFIN_PROFILE
umask 077
mkdir -p .buen-fin-local
.venv/bin/python3 scripts/login_tunnel.py render --profile-file "$BUENFIN_PROFILE" > .buen-fin-local/local.buenfin.tunnel.plist &&
plutil -lint .buen-fin-local/local.buenfin.tunnel.plist
```

3. Para hacer el cambio, espera a que terminen las búsquedas y detén el proceso anterior desde su propio lanzador. Activa el agente desde la sesión gráfica del usuario:

```sh
mkdir -p "$HOME/Library/LaunchAgents"
install -m 600 .buen-fin-local/local.buenfin.tunnel.plist "$HOME/Library/LaunchAgents/local.buenfin.tunnel.plist" &&
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.buenfin.tunnel.plist"
launchctl print "gui/$(id -u)/local.buenfin.tunnel"
```

4. Repite la prueba en ChatGPT. Para volver al lanzador previo, ejecuta `launchctl bootout "gui/$(id -u)/local.buenfin.tunnel"`, mueve el plist instalado fuera de LaunchAgents y arranca tu lanzador original. El agente opera mientras exista una sesión de usuario y el Mac esté despierto. En esta entrega se validó la generación del plist. La migración del supervisor y el acceso real al llavero requieren la sesión del propietario. [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).

## Resultados del 28 de noviembre de 2026

| Prueba | Resultado observado |
|---|---|
| Línea base | 32/33 Python y comparador Node correcto. El permiso de macOS impidió abrir Chromium en la prueba de renderizado del DOM. |
| Versión 0.3.0 | 52/53 Python, incluidas las 20 pruebas nuevas. Mismo impedimento de Chromium. Node correcto y nueve herramientas en el transporte stdio. |
| AKEENi XSTO | Dos publicaciones únicas en 8.77 s y dos lecturas HTTP. La cartera base se verificó en 4.97 s con una lectura y precio de 84.99 USD. La repetición tardó 0.001 s con cero lecturas. Envío e impuestos pendientes. [Ficha](https://akeeni.com/product/xsto-wallet/) |
| Seiko SRPK87 | Referencia y variante disponibles por 10,110.00 MXN. Dos lecturas en 8.32 s con reglas robots ya en caché. [Ficha](https://seikomexico.com/products/srpk87?variant=49427306610969) |
| Canon G3170 | En Amazon MX, 0.2.0 devolvió dos candidatos y alcanzó el presupuesto horario. Se observó un accesorio de otra marca. 0.3.0 reproduce y descarta ese caso en pruebas. Se incorporaron enlaces reales de Canon y Mercado Libre pendientes de comprobación. |
| SRPE51K1 y SBSA253 | Enlaces del fabricante incorporados. El texto de referencia regional y la ficha de especificaciones carecen de precio y stock confirmados en esta prueba. |
| FILA 3XM02534 | Candidato de Palacio con referencia regional `3XM02534_001`. Quedan pendientes talla, disponibilidad y precio final. |
| AllSaints | Ficha candidata de Nordstrom sobre la prenda de merino con cierre. Talla S pendiente de verificación. |
| Ropa japonesa | Tres fichas externas incorporadas de Mercari, Rakuma y Yahoo Auctions. La disponibilidad y la adjudicación no se comprobaron. Net Shinei devolvió 503. |
| Carga local sintética | Mac arm64, SQLite, 4,000 ofertas en 40 lotes y 100 consultas de referencia. Ingesta 0.429 s, p95 de búsqueda 0.55 ms, CPU 0.419 s, pico de 18.03 MiB del proceso y base de 5.80 MiB. Es una medición local de una ejecución. |

La muestra de comercio real es insuficiente para calcular una precisión global por marketplace. Los ensayos usaron cero llamadas a proveedores facturables. El cómputo del catálogo ocurre en el Mac. Las cuotas de conversación dependen del plan y del modelo. [Límites de ChatGPT y Codex](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits).
