// Zero-network comparison engine. Input observations from approved sources.
function evaluate(input) {
  const normalize = s => String(s||"").toUpperCase().replace(/[^A-Z0-9]/g,"");
  const groups = Object.fromEntries(input.targets.map(t=>[t.model,new Set([t.model,...t.aliases].map(normalize))]));
  const seen = new Set(), rows=[];
  const money = (x,allowZero=false)=>typeof x==="number"&&Number.isFinite(x)&&(allowZero?x>=0:x>0);
  for(const raw of input.offers){
    const r={...raw}; 
    const u=String(r.url||"").match(/^https:\/\/([a-z0-9.-]+)(\/[^#\s]*)?(?:#[^\s]*)?$/i);
    if(!u){rows.push({...r,status:"excluded",reasons:["invalid_url"]});continue;}
    const [path,query=""]=(u[2]||"/").split("?"); const q=query.split("&").filter(x=>x&&!/^(utm_|gclid=|fbclid=|ref=)/i.test(x)).join("&");
    const link="https://"+u[1].toLowerCase()+path+(q?"?"+q:"");
    const key=[link,r.seller||"",r.model].join("|");if(seen.has(key))continue;seen.add(key);
    const matched=groups[r.target]?.has(normalize(r.model))??false;
    const reasons=[];
    if(!matched) reasons.push("different_model");
    if(r.stock==="out") reasons.push("out_of_stock");
    if(r.condition==="used"||r.condition==="refurbished") reasons.push("not_new");
    if(r.trust==="unverified"||r.conflict===true) reasons.push("seller_or_identity_unverified");
    if(r.evidence!=="product_page") reasons.push("not_verified_product_page");
    if(r.stock!=="in") reasons.push("stock_not_confirmed");
    if(r.condition!=="new") reasons.push("condition_not_confirmed");
    if(r.freshness!=="today") reasons.push("not_today");
    if(!money(r.price))reasons.push("price_unknown");
    if(r.currency!=="MXN")reasons.push("foreign_currency");
    if(!money(r.shipping,true))reasons.push("shipping_unknown");
    if(!money(r.extraTaxes,true))reasons.push("taxes_unknown");
    const excluded=reasons.some(x=>["different_model","out_of_stock","not_new"].includes(x));
    const total=money(r.price)&&money(r.shipping,true)&&money(r.extraTaxes,true)?Math.round((r.price+r.shipping+r.extraTaxes)*100)/100:null;
    const conditionalTotal=total!==null&&money(r.couponPercent)&&r.couponPercent<=100?Math.round((r.price*(1-r.couponPercent/100)+r.shipping+r.extraTaxes)*100)/100:null;
    rows.push({...r,url:link,status:excluded?"excluded":reasons.length?"pending":"comparable",reasons,total,conditionalTotal});
  }
  rows.sort((a,b)=>a.target.localeCompare(b.target)||({comparable:0,pending:1,excluded:2}[a.status]-{comparable:0,pending:1,excluded:2}[b.status])||(a.currency===b.currency?(a.total??a.price??Infinity)-(b.total??b.price??Infinity):a.currency==="MXN"?-1:b.currency==="MXN"?1:a.currency.localeCompare(b.currency)));
  return {observedAt:input.observedAt,counts:Object.fromEntries(["comparable","pending","excluded"].map(s=>[s,rows.filter(r=>r.status===s).length])),rows};
}
module.exports={evaluate};
if(require.main===module){const fs=require('node:fs');const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));console.log(JSON.stringify(evaluate(input),null,2));}
