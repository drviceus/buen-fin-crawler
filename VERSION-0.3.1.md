# BuenFin-Mac 0.3.1

## Actualizar desde 0.3.0

En Terminal, con el túnel habitual en marcha, actualiza la copia que ya contiene la versión 0.3.0. Git se detendrá si el avance requiere resolver cambios locales.

```sh
cd "$HOME/BuenFin/buen-fin-crawler" &&
git fetch origin refs/heads/buenfin-0.3.1 &&
git merge --ff-only FETCH_HEAD &&
.venv/bin/python3 scripts/probar_mcp.py --comercial
```

El comprobador abre un proceso MCP independiente, negocia la versión y comprueba nueve herramientas. En la prueba comercial debe encontrar la cartera XSTO, verificar una oferta de AKEENi y otra de Seiko y comparar sus importes. Si hay una pausa comercial, conserva el diagnóstico y respeta la espera del comercio. Los controles, el historial y las búsquedas se guardan en la misma carpeta privada `.buen-fin-local/`.

## Usarlo en una conversación habitual

Selecciona BuenFin-Mac en el chat. Pide «Llama a estado_buenfin y muestra versión, arquitectura y recibo». Espera `0.3.1`, `arm64` y un recibo nuevo. Si el servidor sigue en 0.3.0, el proceso anterior sigue atendiendo. Si el servidor ya responde 0.3.1 y la interfaz sigue rechazando el campo `continuacion`, actualiza las acciones de la conexión existente y abre otro chat.

Prueba «Busca la cartera AKEENi XSTO y corbatas delgadas de punto. Ejecuta las tareas externas con Shop o búsqueda web, incorpora los hallazgos, verifica una variante por producto y compara los costos conocidos. Dame la continuación y las tiendas efectivamente consultadas». En un segundo chat pide «Reanuda esta continuación y muestra las fichas verificadas». También se pueden recuperar los ocho identificadores recientes con `metricas_buenfin`.

1. `planificar_busqueda` recupera antecedentes y prepara consultas ES/EN/JA. `buscar_lote` consulta las fuentes locales habilitadas y entrega `continuacion`, `pendientes`, cobertura y paginación.
2. El cliente ejecuta una de las opciones de `ejecutar_una`. Para TinyFish debe constar que Search/Fetch entra en la modalidad gratuita. En `incorporar_fichas` conserva los campos `fuente`, `continuacion`, `tarea` y `resultado`. Usa `resultados_web` para URL, título y fragmento originales, `variantes_shop` para variantes con su importe en unidades menores, o `fichas` para observaciones normalizadas. Adjunta la fecha con zona horaria cuando la fuente la indique. Las búsquedas vacías se registran con `sin_resultados` y lista vacía. Si quedan páginas del proveedor, usa `parcial`.
3. Envía `argumentos_verificar` a `verificar_fichas` y `siguiente_comparar_costos` a `comparar_costos`. Usa `buscar_lote` con solo `continuacion` para recuperar pendientes sin repetir las lecturas locales. La respuesta distingue lecturas HTTP, caché, recibos externos, publicaciones únicas y comprobaciones recientes. Un precio entregado en MXN requiere moneda, costos y tipo de cambio documentados.

## Cobertura observada el 28 de noviembre de 2026

Pruebas comerciales en el MCP de ensayo, con Shop y búsqueda web coordinados por el cliente. Se incorporaron 24 identificadores distintos de publicaciones externas. Hubo consultas dirigidas a 14 dominios y una búsqueda general en Shop. Una consulta de índice sobre un dominio cuenta como consulta externa. Las fichas directamente verificadas para los requisitos del comprador fueron las tres indicadas abajo. La muestra no permite estimar precisión global.

| Prueba | Evidencia y límite |
|---|---|
| AKEENi XSTO Wallet | Búsqueda estadounidense por XSTO. Dos publicaciones descubiertas. Cartera exacta disponible a 84.99 USD. El Phone Mount se clasificó como accesorio. [Cartera](https://akeeni.com/product/xsto-wallet/) |
| Seiko SRPK87 | Referencia y variante verificadas, disponible a 10,110.00 MXN. [Seiko México](https://seikomexico.com/products/srpk87?variant=49427306610969) |
| Corbatas delgadas de punto | Tras el descubrimiento con Shop, Frederick Thomas confirmó su variante a 19.99 GBP. The Tie Store publicó 24.99 GBP para otra corbata delgada, con tejido de punto pendiente. Dos y tres lecturas HTTP, respectivamente. [Frederick Thomas](https://frederickthomas.co.uk/products/navy-blue-skinny-cable-knit-tie?variant=38048992166080) · [The Tie Store](https://www.thetiestore.co.uk/products/black-skinny-silk-tie?variant=14612463878193) |
| Canon G3170 | Ficha localizada en Canon. Mercado Libre respondió HTTP 403. En la prueba de producción Amazon MX ya tenía 20 navegaciones en la ventana de una hora. Sin oferta verificable del marketplace en ese ensayo. |
| Seiko SRPE51K1 | Candidatos externos de Rakuten y Yahoo Shopping. Sufijo exacto, vendedor y stock siguen pendientes de comprobación conjunta. |
| FILA 3XM02534 | Variante regional 3XM02534_001 encontrada en Palacio. Talla y costo final pendientes. [Palacio de Hierro](https://www.elpalaciodehierro.com/fila-tenis-para-correr-flex-newday-ninos-45303985.html) |
| AllSaints merino full zip S | Ficha localizada en eBay. Stock actual y costo a México pendientes. [eBay](https://www.ebay.com/itm/157845695545) |
| Prendas japonesas usadas | Candidatos en Mercari, Rakuma y Yahoo Auctions. Apareció un accesorio textil. Shinei devolvió páginas de categoría. Disponibilidad y condiciones de adjudicación pendientes. |

AliExpress no produjo una ficha aceptada en esta muestra. Tampoco se acreditó una oferta exacta en Amazon Japón ni en los demás retailers mexicanos a partir de una ruta generada. Ninguna de las comparaciones acreditó todos los cargos hasta México.

### Vías de acceso

- AKEENi usa WooCommerce Store API. Seiko México, OTAA, The Tie Store y Frederick Thomas tienen lectores de catálogo y variantes Shopify. OTAA queda pendiente de validación comercial. Una tienda independiente incorporada por URL requiere un lector autorizado para verificarse en el Mac.
- Amazon MX conecta el crawler histórico al lote cuando se pide explícitamente la tienda con marca y modelo. Comparte el presupuesto, caché, pausas y protección contra ejecuciones simultáneas. Mercado Libre oficial queda pendiente de validación de identidad. Las rutas `ml_api`, `rakuten_api` y `yahoo_shopping_api` son optativas en `.buen-fin-local/fuentes.json` bajo `lectura_autorizada`. Una lista personalizada sustituye los valores predeterminados. Conserva las fuentes que ya tengas autorizadas y añade `amazon_crawler` si corresponde.
- Las APIs japonesas requieren credenciales propias previamente autorizadas en Keychain, cuenta `buenfin`, servicios `BuenFin.Rakuten.AppID`, `BuenFin.Rakuten.AccessKey` y `BuenFin.YahooShopping.ClientID`. Se probaron parsers y ausencia de credencial. Su operación comercial autenticada sigue pendiente. [Rakuten](https://webservice.rakuten.co.jp/documentation/ichiba-item-search) · [Yahoo Shopping](https://developer.yahoo.co.jp/webapi/shopping/v3/itemsearch.html)
- eBay, AliExpress, Amazon Japón, Mercari, Rakuma y cadenas mexicanas admiten descubrimiento por búsquedas externas dirigidas y recepción de evidencias. Activar una lectura local exige autorización de la fuente. eBay Browse en producción tiene requisitos de acceso propios. [eBay Developers](https://developer.ebay.com/api-docs/buy/static/buy-requirements.html)

## Ejecución en segundo plano en macOS

El relevo requiere la sesión gráfica del propietario, el mismo identificador del túnel y la credencial existente. En la prueba del Mac se validó el plist con un perfil de ensayo. El llavero no proporcionó el elemento requerido y launchd no permitió cargar un agente de prueba en esa sesión. El túnel manual continuó atendiendo 0.3.0.

1. Desde otra Terminal, entra en el repositorio. Si ya tienes un perfil YAML equivalente, indica su ruta absoluta mediante `IFS= read -r P`. Si necesitas recrear el perfil local para el túnel existente, usa estos comandos. Al ejecutar `read`, introduce el identificador actual. Usa un nombre distinto si ya existe ese perfil.

```sh
cd "$HOME/BuenFin/buen-fin-crawler"
umask 077
mkdir -p .buen-fin-local
IFS= read -r BUENFIN_ID
P="$PWD/.buen-fin-local/buenfin.yaml"
test ! -e "$P" && /opt/homebrew/bin/tunnel-client init \
  --sample sample_mcp_stdio_local --profile-dir "$PWD/.buen-fin-local" \
  --profile buenfin --tunnel-id "$BUENFIN_ID" \
  --mcp-command "$PWD/.venv/bin/python3 $PWD/scripts/buenfin_mcp.py" \
  --health-listen-addr 127.0.0.1:0
```

2. Comprueba que el perfil especifica la variable `env:CONTROL_PLANE_API_KEY`. Desde Acceso a Llaveros guarda, si falta, la credencial **existente** con nombre `BuenFin.Tunnel` y cuenta `buenfin`. No pegues su valor en el chat ni en la línea de comandos. Prepara el agente y espera el resultado `Plist válido. Credencial presente: True`.

```sh
.venv/bin/python3 scripts/instalar_servicio.py preparar --profile-file "$P"
```

3. Obtén del lanzador anterior la URL base de salud local, con el puerto y sin la ruta `/ui`. Introdúcela con `IFS= read -r BUENFIN_OLD`. Cuando hayan terminado las búsquedas y el paso anterior haya tenido éxito, detén el lanzador manual con Ctrl-C en su Terminal. Activa el agente y comprueba su conexión.

```sh
.venv/bin/python3 scripts/instalar_servicio.py activar --profile-file "$P" --url-anterior "$BUENFIN_OLD" &&
.venv/bin/python3 scripts/instalar_servicio.py estado
```

4. Comprueba la versión y una consulta en ChatGPT normal. Cierra Terminal y repite `estado_buenfin` desde otro chat. Debe devolver un recibo nuevo con el Mac despierto y la sesión de usuario abierta. Para revertir al lanzador manual, descarga el agente con `launchctl bootout "gui/$(id -u)/local.buenfin.tunnel"`, mueve su plist desde `~/Library/LaunchAgents/` a una carpeta privada de respaldo y vuelve a ejecutar tu lanzador anterior.

## Mediciones y pruebas reproducibles

En el Mac ARM64, el proceso MCP de ensayo consumió 0.07 % CPU y 17.58 MiB de memoria pico durante 3.07 s en reposo. Buscar y verificar XSTO tomó 4.85 s con 3.23 % CPU, 35.38 MiB de pico, una lectura HTTP y descubrimiento en caché. Esta medición corresponde al proceso stdio. El acceso al PID del túnel estuvo restringido. Tras el relevo, mide ambos procesos desde la sesión del propietario. Una búsqueda simultánea desde ChatGPT permite también observar el túnel bajo tráfico.

```sh
BUENFIN_PID=$(launchctl print "gui/$(id -u)/local.buenfin.tunnel" | awk '/pid =/{print $3;exit}')
.venv/bin/python3 scripts/medir_recursos.py --reposo 10 --pid-tunel "$BUENFIN_PID"
.venv/bin/python3 -m unittest discover -s tests
node --test tests/test_compare.cjs
```

En la copia de publicación pasaron 64 pruebas Python, incluida la prueba DOM con Chromium, el comparador Node y la prueba comercial por transporte stdio. En la sesión restringida del Mac, Chromium no pudo abrirse durante la prueba DOM. Se verificaron las fichas comerciales y los resultados se reprodujeron en la copia de publicación. Ninguna prueba usó una API facturable.
