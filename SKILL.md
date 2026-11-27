---
name: buen-fin-crawler
description: Busca ofertas por referencia exacta en México, con Playwright local y búsqueda web nativa como respaldo. No usa Apify, servicios de scraping de pago, proxies de pago ni APIs con cargos. Activa para comparar precios, promociones, disponibilidad y vendedores.
---
# Buen Fin Crawler

1. Extraer marca, referencias exactas y variantes equivalentes del producto. No sustituir modelos sin permiso. Separar nuevos, usados y reacondicionados.
2. Ejecutar `python scripts/crawler.py --brand Seiko --models SRPK87 SRPE51K1 --pages 2 --output resultados.json` desde la raíz de la skill. Adaptar argumentos al producto. Dependencias: `requirements.txt`, Chromium instalado. Respetar términos y robots de cada sitio, consultas moderadas, sin eludir CAPTCHA, autenticación, bloqueos de acceso o restricciones del entorno.
3. Inspeccionar `coverage`, `audit`, `results` y `candidates`. Si el acceso falla, reportar cobertura incompleta, no ausencia de ofertas. Si es posible, complementar mediante búsqueda web nativa disponible en el host, sin APIs facturadas; distinguir resultados de búsqueda de datos del crawler. No usar Apify sin autorización explícita nueva.
4. Revisar ficha directa, marca, número de modelo, condición, vendedor, disponibilidad y garantía. Excluir agotados y referencias no coincidentes; señalar inconsistencias sin declarar falsificación sin evidencia. No recomendar como original una oferta no acreditada.
5. Comparar en MXN: precio de contado, envío, impuestos/cargos confirmados y descuentos aplicables. Un envío desconocido NO es gratis. No tratar descuentos bancarios condicionales como universales. Total parcial no implica precio final de checkout.
6. Presentar enlaces directos y hora de consulta, primero ofertas con disponibilidad y costos confirmados; separar candidatos pendientes de validar. Registrar limitaciones, fuentes y alternativas; no inventar resultados.

Adaptadores iniciales: Amazon MX, Mercado Libre MX; Liverpool, Walmart y Palacio con extractor genérico experimental. Los selectores deben validarse en las páginas reales. El crawler no inicia sesión, no compra, no crea cuentas, no monitorea en segundo plano.

## v0.3
Usar `--seed-file seeds/seiko.json` para la prueba de referencia. Para otros productos crear un JSON con objetos store, model, url (enlaces publicos confirmados). Las semillas se consultan primero; no se intenta otra ruta de la misma tienda tras detectar control de acceso. Los resultados HTTP 200 sin tarjetas o datos comprobables se marcan como no verificados. No usar APIs oficiales sin credenciales autorizadas: Mercado Libre requiere OAuth y Amazon Creators API exige elegibilidad de afiliados. En caso de bloqueo, utilizar la búsqueda web nativa como fuente separada.
