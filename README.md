# BuenFin-Mac 0.3.1

Busca desde ChatGPT, ejecuta lecturas autorizadas en el Mac y conserva búsquedas y evidencias en SQLite. La versión 0.3.1 incluye continuación entre chats, consultas externas ejecutables y métricas que separan rutas, lecturas y fichas verificadas. [Instalación, resultados comerciales y relevo del túnel](VERSION-0.3.1.md). [Versión anterior](VERSION-0.3.0.md).

## Crawler y comparador anteriores

Crawler de ofertas en México basado en [Microsoft Playwright Python](https://github.com/microsoft/playwright-python) y Beautiful Soup. No requiere Apify, llaves de API ni servicios de scraping de pago. No garantiza que las tiendas permitan acceso automatizado; seguir sus términos y robots aplicables.

## GitHub Actions

En Actions > Buen Fin Crawler v0.3 (gratis) > Run workflow, introducir marca y referencias públicas separadas por espacios. El workflow solo permite ejecución en repositorios públicos, con un runner estándar de Linux y un límite de 8 minutos. No requiere secretos ni almacena artefactos. Los resultados se imprimen en el log público Report JSON. No introducir datos personales, direcciones ni credenciales. GitHub aplica sus propios términos y límites de uso. La primera prueba consulta Seiko SRPK87 y SRPE51K1.

## Ejecución local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
python scripts/crawler.py --brand Seiko --models SRPK87 SRPE51K1 --seed-file seeds/seiko.json --pages 2 --output resultados.json
```

## Salida y limitaciones

El JSON contiene results, candidates, audit, coverage y paid_api_calls. Un envío desconocido no es gratis; el total parcial no representa necesariamente el checkout. Las pruebas con HTML sintético no son datos de tiendas. Los adaptadores Amazon y Mercado Libre son específicos; Liverpool, Walmart y Palacio usan un extractor genérico experimental. No se certifica autenticidad, no se extraen todos los vendedores o cupones, no se incluyen impuestos finales, no se eluden controles de acceso ni se realiza compra. El acceso bloqueado se reporta como cobertura incompleta.

SKILL.md describe el procedimiento reutilizable. Publicarlo aquí no instala automáticamente una skill en ChatGPT.

## Cambios v0.3
Las fichas de referencia se cargan desde seeds/seiko.json. El motor detecta páginas de desafío y redirecciones de bloqueo aun con HTTP 200; si no hay tarjetas reconocibles, registra unverified_search. No considera una consulta vacía prueba de inexistencia. Amazon Creators API y Mercado Libre OAuth no están habilitadas; no se envían credenciales ni se cobran APIs externas.

## Flujo principal: Buen Fin Local (Codex)

La skill en `.agents/skills/buen-fin/SKILL.md` se descubre en Codex al abrir una copia local de este repositorio. Usar Codex Local con el complemento oficial Chrome autorizado. No requiere ejecutar GitHub Actions para cada búsqueda. El navegador local no está validado todavía en este proyecto. Planificar consultas sin red: `node scripts/plan-search.cjs Seiko SRPK87 SRPE51K1`. Comparar observaciones con `node scripts/compare.cjs observaciones.json`. Mantener el historial local en `.buen-fin-local/`, ignorado por Git. No usar credenciales ni publicar datos personales. Los crawlers remotos anteriores son experimentos históricos, no la ruta principal.
