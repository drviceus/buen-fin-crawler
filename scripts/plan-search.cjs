// Local, zero-network query planner.
function plan(brand,models,opts={}){
 const country=opts.country||"MX";const sites=opts.domains||["amazon.com.mx","mercadolibre.com.mx","liverpool.com.mx","elpalaciodehierro.com","walmart.com.mx"];
 const all=[];const add=(source,model,query,url)=>all.push({source,model,query,...(url?{url}:{})});
 for(const model of models){
  const q=[brand,model].filter(Boolean).join(" ").trim();const exact=[brand,`"${model}"`].filter(Boolean).join(" ");
  add("web",model,`${exact} precio ${country==="MX"?"México":country}`);
  for(const site of sites)add("web-domain",model,`site:${site} ${exact}`);
  if(country==="MX"){
   add("chrome-amazon",model,q,`https://www.amazon.com.mx/s?k=${encodeURIComponent(q)}`);
   add("chrome-mercadolibre",model,q,`https://listado.mercadolibre.com.mx/${encodeURIComponent(q).replace(/%20/g,"-")}`);
   add("chrome-shopping",model,q,`https://www.google.com/search?tbm=shop&gl=mx&hl=es&q=${encodeURIComponent(q)}`);
  }
 }
 return {country,queries:all,note:"Plan only; no network calls. Choose sources and permitted access before executing. Deduplicate and verify finalists."};
}
module.exports={plan};
if(require.main===module){const [brand,...models]=process.argv.slice(2);if(!brand||!models.length||brand==='--help'){console.log('Usage: node scripts/plan-search.cjs BRAND MODEL [MODEL ...]');process.exit(brand==='--help'?0:1)}console.log(JSON.stringify(plan(brand,models),null,2));}
