---
name: buen-fin
description: Buscar y comparar productos, ofertas, precios y disponibilidad en México o mercados internacionales solicitados, usando Chrome local autorizado, búsqueda web nativa y catálogos gratuitos; sin APIs facturables.
---
# Buen Fin Local

Objetivo: maximizar ofertas únicas verificadas y ahorro real por unidad de tiempo, no número de herramientas ni de llamadas. No comprar ni iniciar checkout sin petición expresa. No consumir créditos de pago, saldo o contratar servicios. Las cuotas incluidas del propio ChatGPT/Codex no son ilimitadas.

## 1. Preflight
- Usar Codex Local en el Mac y el complemento oficial de Chrome seleccionado por el usuario (@Chrome). No instalar otro navegador, habilitar debugging, elevar privilegios ni cambiar permisos si ya funciona.
- Comprobar acceso con una pestaña comercial autorizada. Si no hay conexión, informar el error real, no asumir acceso; solicitar solo la acción mínima para habilitarlo. No usar herramientas que no estén disponibles.
- Para TinyFish, comprobar que Search/Fetch están en tarifa gratuita y dentro de límites; si no se puede establecer, omitir. Nunca Agent, Browser, Monitor, Deep Research, Set ni servicios de pago. Shop es complemento de descubrimiento, no prueba de entrega nacional. No depender de Logimu ni de otros servicios de cuota diaria escasa.
- Utilizar exclusivamente páginas públicas o páginas comerciales que el usuario haya autorizado y que permitan el acceso. Respetar términos, robots aplicables y límites; ante CAPTCHA, denegación, 429 o control de acceso, detener esa fuente. No recurrir a técnicas de evasión, proxies, rotación de identidades, endpoints privados o credenciales de sesión. No leer correos, cuentas bancarias, cookies ni otros datos privados.

## 2. Plan de consultas y descubrimiento
- Identificar marca, modelo, referencia fabricante, ASIN/GTIN/EAN cuando estén sustentados, variantes regionales documentadas y requisitos reales (talla, condición, etc.). No imponer filtros de precio tempranos ni sustituir modelos sin autorización.
- Generar consultas mediante scripts/plan-search.cjs si está disponible (ver README del repositorio o ejecución con --help). Ejecutar en paralelo las búsquedas permitidas por fuentes independientes, no abrir una pestaña por cada palabra clave. Primer pase: búsqueda web nativa general y por dominios, catálogo nativo de productos si existe, TinySearch gratuito si está disponible y Shop cuando pueda añadir comercios. Consultar Google Shopping mediante su interfaz normal si está accesible y es permitido. Usar las tiendas especializadas según categoría.
- En Chrome local, abrir la búsqueda normal de Amazon y Mercado Libre, una pestaña por tienda y consulta de alta señal. Recopilar las tarjetas visibles de la página autorizada (nombre, URL exacta, variante, precio anunciado, etiqueta de stock, vendedor si visible). Utilizar extracción estructurada de contenido renderizado si la herramienta lo admite; si no, leer las tarjetas visibles. No automatizar el acceso a páginas bloqueadas ni ocultar automatización. No inventar selectores o datos. Distinguir resultados patrocinados, accesorios, usados y otros modelos.
- Deduplicar por dominio, identificador del anuncio y variante/vendedor; preservar ofertas de vendedores distintos. No tratar precio de índice o página de resultados como precio confirmado. Evitar volver a consultar enlaces ya descartados en la misma sesión.
- Si hay pocos resultados buenos, ampliar por códigos, variantes de idioma, tiendas oficiales, distribuidores, agregadores, comercios locales e internacionales. Elegir cada siguiente consulta según lo que falta; no repetir a ciegas.

## 3. Verificación selectiva
- Abrir únicamente candidatos con posibilidad real de mejorar el mejor total o aclarar una duda relevante. Empezar con 3–5 por producto/fuente y ampliar si faltan resultados. Consultar varios en un lote cuando TinyFetch gratuito esté disponible, máximo 10 URLs por llamada, respetando límites. No usar TinyFetch para volver a intentar una fuente que ya bloqueó en la misma búsqueda.
- Validar ficha directa, referencia, atributos, condición, vendedor, garantía, existencia, envío al destino y moneda; descartar agotados y referencias incorrectas. No afirmar autenticidad o envío sin evidencia. Registrar fecha y enlace por cada campo relevante.
- Comparar costo total en MXN, separando envío/impuestos desconocidos y cupones condicionados. Para productos importados, conservar moneda original y distinguir tipo de cambio indicativo de cobro final. El menor precio de índice no equivale al mejor precio de compra.
- Usar scripts/compare.cjs para observaciones compatibles con el esquema de examples/seiko-web-2026-11-27.json, o aplicar comparación equivalente. Los datos históricos de ejemplo son exclusivamente pruebas, nunca precios actuales.

## 4. Memoria de trabajo y evaluación
- Guardar únicamente datos comerciales pertinentes en una carpeta local no publicada (por ejemplo .buen-fin-local/): identificadores, URL, referencia, vendedor, moneda, precio, disponibilidad, fecha observada y origen. No guardar datos personales, cookies, tokens ni secretos. No subir búsquedas privadas a GitHub. Reusar identidad y enlaces en futuras búsquedas, pero revalidar precios/stock al momento.
- Registrar cobertura por fuente, número de anuncios únicos, exactos, verificados, descartados, mejor costo total y tiempo medido si disponible. Registrar bloqueo explícito y no confundirlo con falta de ofertas.
- Entregar enlaces directos, precios comprobables y alternativas pendientes separadas. No prometer haber encontrado el mínimo absoluto de todo Internet.
- Prueba de aceptación local: Canon G3170, Seiko SRPK87, Seiko SRPE51K1, FILA 3XM02534, AllSaints merino S full zipper, Akeeni XSTO. Priorizar primero Canon y los dos Seiko para probar cobertura Amazon/ML; avanzar a otros solo según petición/tiempo. La prueba no es exitosa hasta obtener fichas exactas, precios y disponibilidad reales de los marketplaces principales o declarar explícitamente los bloqueos. No medir éxito solo por pruebas sintéticas.
