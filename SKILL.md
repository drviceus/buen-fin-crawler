---
name: buen-fin-crawler
description: Compara ofertas en México mediante búsqueda web nativa, fuentes autorizadas y un comparador local de código abierto. No utiliza Apify ni servicios de pago.
---
# Buen Fin Crawler v0.4 (híbrido)

## Flujo obligatorio
1. Identificar marca y referencias exactas, ASIN/SKU/GTIN y equivalencias explícitamente documentadas. No confundir modelos vecinos.
2. Descubrir candidatos con la búsqueda web nativa del host: consultas por referencia y dominio (Amazon México, Mercado Libre México, tiendas oficiales, cadenas mexicanas y tiendas especializadas), variantes y búsqueda de productos si está disponible. Abrir las fichas directas; conservar evidencia y fecha de la fuente. Un índice antiguo no equivale a precio de hoy. Si una página bloquea acceso, marcarla como no verificable; no eludir controles. Usar APIs oficiales solo con autorización y sin cargos. El crawler Playwright de v0.3 queda como opción donde el sitio permite acceso, no como requisito ni como respaldo automático frente a bloqueos.
3. Preparar JSON siguiendo examples/seiko-web-2026-11-27.json: targets con model y aliases; offers con target, model, seller, url, price, currency, stock (in/out/unknown), condition (new/used/refurbished/unknown), trust (established/unverified), evidence (product_page/catalog/blocked/index), freshness (today/last_week/older/unknown), shipping, extraTaxes, couponPercent y nota cuando proceda. Desconocido = null. No confundir envío gratis con envío internacional gratis. Precio minorista mexicano con impuestos incluidos implica extraTaxes=0 solo cuando razonablemente sustentado; señalar supuestos. Los datos de ejemplo son una observación histórica y jamás se actualizan por ejecutar el comparador.
4. Ejecutar `node scripts/compare.cjs observaciones.json` o aplicar la misma función evaluate en un entorno autorizado. El motor no realiza llamadas de red. Comparar dentro de cada referencia y moneda; separar comparable, pending y excluded. Cupones son condicionales hasta verificar checkout. Revisar vendedor y anomalías manualmente, no afirmar falsificación sin evidencia.
5. Entregar resultados con enlaces directos, fuente y fecha, costos conocidos y pendientes; no presentar anuncios agotados o sin autenticidad/identidad mínimamente acreditada como recomendaciones. Si Amazon o Mercado Libre no son verificables, decirlo y buscar alternativas. No usar Apify ni servicios que generen cargos sin autorización explícita. No confundir publicación de esta skill con instalación en ChatGPT.

## Pruebas
`node tests/test_compare.cjs` y `node scripts/compare.cjs examples/seiko-web-2026-11-27.json`. Los datos de ejemplo son públicos y no incluyen datos personales. La comparación es local; el descubrimiento depende de la búsqueda web del asistente y no se automatiza mediante GitHub Actions. No almacenar datos personales o credenciales en este repositorio público.
