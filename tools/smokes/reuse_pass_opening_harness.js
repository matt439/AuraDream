// Extracted from smoke-reuse-pass-opening.json (fatal setup harness).
(() => {
  const q = window.__rp = { origin:location.origin, realFetch:window.fetch.bind(window),
    owned:new Set(), images:new Set(), runs:new Set(), ids:{}, records:{}, permits:[], mutations:[],
    reads:new Map(), readEvents:[], actions:new Map(), runActions:new Map(), opens:[], shown:[],
    violations:[], jsErrors:[], failures:[], finishes:[], streams:new Map(),
    pendingReuse:null, lookupTag:null, pendingRun:null };
  q.assert = (condition, message) => { if (!condition) throw Error(message); };
  q.until = async (predicate, milliseconds=45000) => {
    const end=Date.now()+milliseconds;
    while (Date.now()<end) { if (predicate()) return true; await new Promise(resolve=>setTimeout(resolve,40)); }
    return false;
  };
  q.read = async path => {
    const url=new URL(path,location.href); q.assert(url.origin===q.origin,'read left owned origin');
    const response=await q.realFetch(url.href); q.assert(response.ok,'owned read refused: '+url.pathname+' '+response.status);
    return response.json();
  };
  q.panel = () => JSON.stringify(reuseFields());
  q.dialog = () => JSON.stringify({open:els.refineDialog.open, source:refineSource?.id??null,
    values:refineValues(), title:els.refineTitle.textContent, reused:els.refineReused.textContent});
  q.safe = () => location.origin===q.origin && !q.violations.length && !q.jsErrors.length
    && !q.failures.length && !q.permits.length && !q.pendingReuse && !q.pendingRun;
  q.allow = (body, label) => {
    q.assert(!q.permits.length && !q.ids[label], 'another mutation is pending or label reused');
    if (body.refine!=null) q.assert(q.images.has(body.refine),'pass mutation source is not owned');
    const grant={path:'/api/generate',body:JSON.stringify(body),label,seen:false,ready:false};
    q.permits.push(grant); return grant;
  };
  q.mark = () => {
    for (const [name,record] of Object.entries(q.records)) {
      const card=els.gallery.querySelector('.card[data-id="'+record.id+'"]');
      q.assert(card,'owned record has no actual gallery card: '+name); card.dataset.smokeImage=name;
    }
  };
  q.arm = (name,tag,mode='hold-pass') => {
    const rec=q.records[name]; q.assert(rec && q.images.has(rec.id) && q.images.has(rec.refine),'reuse source/pass is not owned');
    q.assert(!q.pendingReuse && !q.reads.has(tag),'reuse intent already armed');
    q.assert(['pass','hold-pass','404','hold-404','500','hold-500'].includes(mode),'unknown read mode');
    const grant={tag,name,path:'/api/images/'+rec.refine,mode,seen:false,ready:false,released:!mode.startsWith('hold-')};
    if (!grant.released) grant.wait=new Promise(resolve=>{grant.release=resolve;});
    q.reads.set(tag,grant); q.pendingReuse=tag; q.mark();
  };
  q.ready = async tag => {
    q.assert(await q.until(()=>{ const a=q.actions.get(tag); q.assert(!a?.error,'Reuse handler rejected: '+a?.error); return q.reads.get(tag)?.ready; }), 'source lookup did not answer: '+tag);
  };
  q.done = async tag => {
    q.assert(await q.until(()=>{const a=q.actions.get(tag); q.assert(a&&!a.error,'Reuse handler rejected: '+(a?.error||tag)); return a.done;}),'Reuse handler did not settle: '+tag);
  };
  q.releaseDone = async tag => {
    const grant=q.reads.get(tag); q.assert(grant?.seen && grant.ready && !grant.released,'read is not held: '+tag);
    grant.released=true; grant.release(); await q.done(tag);
  };
  const realReusePass=reusePass;
  reusePass=function(rec) {
    const tag=q.pendingReuse, grant=q.reads.get(tag);
    q.assert(grant && grant.name && rec.id===q.records[grant.name].id,'unarmed pass Reuse');
    q.pendingReuse=null; const action={done:false}; q.actions.set(tag,action);
    q.lookupTag=tag;
    let promise;
    try { promise=realReusePass(rec); } finally { q.lookupTag=null; }
    q.assert(promise&&typeof promise.then==='function','Reuse helper returned no Promise');
    void promise.then(()=>{action.done=true;},error=>{action.error=String(error);q.failures.push(action.error);action.done=true;});
    return promise;
  };
  const realOpen=openRefine;
  openRefine=function(rec,pass=null) { q.opens.push({source:rec.id,pass:pass?.id??null}); return realOpen(rec,pass); };
  const realShowError=showError;
  showError=(...args)=>{q.shown.push(String(args[0]??''));return realShowError(...args);};
  const realFinish=finishJob;
  finishJob=(id,data,options)=>{q.finishes.push({id,status:data.status,count:data.image_count});return realFinish(id,data,options);};
  const realRun=runRefine;
  runRefine=function() {
    const label=q.pendingRun; q.assert(label,'unarmed Refine run'); q.pendingRun=null;
    const action={done:false}; q.runActions.set(label,action); const promise=realRun();
    void promise.then(()=>{action.done=true;},error=>{action.error=String(error);q.failures.push(action.error);action.done=true;});
    return promise;
  };
  const RealEventSource=window.EventSource;
  window.EventSource=class extends RealEventSource {
    constructor(url,options) {
      const address=new URL(url,location.href), match=/^\/api\/jobs\/([^/]+)\/stream$/.exec(address.pathname);
      if (address.origin!==q.origin || !match || !q.owned.has(match[1])) {q.violations.push('unowned stream');throw Error('unowned stream');}
      q.streams.set(match[1],(q.streams.get(match[1])||0)+1);super(url,options);
    }
  };
  window.addEventListener('error',event=>q.jsErrors.push(String(event.message||'window error')));
  window.addEventListener('unhandledrejection',event=>q.jsErrors.push(String(event.reason)));
  window.fetch=async(input,options)=>{
    const url=new URL(typeof input==='string'||input instanceof URL?input:input.url,location.href);
    const method=String(options?.method??(input instanceof Request?input.method:'GET')).toUpperCase();
    const path=url.pathname+url.search;
    if(url.origin!==q.origin){q.violations.push('off-origin '+method);throw Error('off-origin request');}
    if(method==='GET' || method==='HEAD') {
      const grant=q.lookupTag&&q.reads.get(q.lookupTag);
      if(method!=='GET'||!grant||grant.path!==path)return q.realFetch(input,options);
      q.assert(!grant.seen,'source read grant reused');grant.seen=true;
      const mode=grant.mode.replace(/^hold-/,''),event={tag:grant.tag,path,forwarded:false,ignoredAbort:grant.tag==='old-success'&&!!options?.signal};q.readEvents.push(event);
      let response;
      if(mode==='pass') {
        // Only the first declared late-success gate simulates abort-insensitive delivery.
        const {signal,...unaborted}=options??{};
        event.forwarded=true;response=await q.realFetch(input,grant.tag==='old-success'?unaborted:options);
        const actual=await response.clone().json();
        q.assert(response.ok&&actual.id===q.records[grant.name].refine&&q.images.has(actual.id),'held source body is not the actual owned record');
      } else {
        response=new Response(JSON.stringify(mode==='404'?{detail:'unknown image',code:'image_unknown'}:{detail:'Controlled current source read failure'}),
          {status:Number(mode),headers:{'Content-Type':'application/json'}});
      }
      grant.ready=true;if(!grant.released)await grant.wait;return response;
    }
    const finish=/^\/api\/runs\/([^/]+)\/finish\/preview$/.exec(url.pathname);
    if(method==='POST'&&!url.search&&(['/api/grid/preview','/api/prompt/analyze','/api/prompt/measure'].includes(url.pathname)
      ||(finish&&q.runs.has(decodeURIComponent(finish[1])))))return q.realFetch(input,options);
    const body=options?.body??null;
    const at=q.permits.findIndex(grant=>grant.path===path&&grant.body===String(body));
    if(method!=='POST'||at<0){q.violations.push(method+' '+path);throw Error('unapproved mutation: '+method+' '+path);}
    const grant=q.permits.splice(at,1)[0];grant.seen=true;q.mutations.push({label:grant.label,path});
    const response=await q.realFetch(input,options);grant.status=response.status;
    if(response.ok){
      const accepted=await response.clone().json();q.assert(/^[a-f0-9]{12}$/.test(accepted.job_id)&&!q.owned.has(accepted.job_id)&&!(accepted.more?.length),'invalid actual job receipt');
      q.owned.add(accepted.job_id);q.ids[grant.label]=accepted.job_id;grant.acceptedId=accepted.job_id;
      if(typeof accepted.run_id==='string')q.runs.add(accepted.run_id);
    }
    grant.ready=true;return response;
  };
  q.jobDone=async label=>{
    q.assert(await q.until(()=>{
      const id=q.ids[label];q.assert(!q.failures.length,'owned submission rejected: '+q.failures.join('; '));
      return !!id&&!busy&&!submitting&&!jobListing&&submissions.size===0&&q.finishes.some(x=>x.id===id);
    }),'owned job did not finish: '+label);
    const job=await q.read('/api/jobs/'+q.ids[label]);q.assert(job.status==='done','owned job did not succeed: '+label);
  };
  q.sourceJob=async()=>{
    const body={prompt:'reuse opening source',width:256,height:256,steps:2,num_images:2,runs:1,seed:19460};
    const grant=q.allow(body,'sources');let refused='',completed=false;
    void startJob('/api/generate',body,{onRefused:error=>{refused=String(error?.message??error);}})
      .catch(error=>{refused=String(error);q.failures.push(refused);}).finally(()=>{completed=true;});
    q.assert(await q.until(()=>{q.assert(!refused&&!(grant.ready&&grant.status>=400),'source submission refused: '+refused+' '+grant.status);q.assert(!(completed&&!grant.acceptedId),'source submission returned without real receipt');return !!grant.acceptedId;}),'source receipt timed out');
    await q.jobDone('sources');const rows=(await q.read('/api/gallery?all_models=true')).items.filter(x=>x.job_id===q.ids.sources).sort((a,b)=>a.id-b.id);
    q.assert(rows.length===2&&rows.every(x=>x.refine==null),'source job did not produce two real direct records');
    [q.records.sourceA,q.records.sourceB]=rows;rows.forEach(x=>q.images.add(x.id));
    resetGallery();q.assert(await q.until(()=>!galleryPending&&rows.every(x=>galleryRecords.some(y=>y.id===x.id))),'source cards not loaded');q.mark();
  };
  q.preparePass=async(label,seed)=>{
    q.assert(els.refineDialog.open&&q.images.has(refineSource?.id),'no owned Refine source');
    els.refineWidth.value='256';els.refineHeight.value='256';els.refineStrength.value='0.5';els.refineSteps.value='4';
    els.refineVersions.value='1';els.refineSeed.value=String(seed);writeRefineBox(els.refinePrompt,'reuse opening '+label);refineChanged();
    q.assert(await q.until(()=>refinePreviewed===JSON.stringify(refineRequest().preview)&&els.refineRun.getAttribute('aria-disabled')==='false'),'actual pass preview did not allow exact request');
    const request=refineRequest();q.assert(request.path==='/api/generate'&&request.body.refine===refineSource.id&&!request.sweep,'unexpected pass request');
    q.allow(request.body,label);q.pendingRun=label;
  };
  q.passDone=async(label)=>{
    await q.jobDone(label);q.assert(await q.until(()=>q.runActions.get(label)?.done&&refineSource===null&&!els.refineDialog.open),'Refine handler/close did not settle');
    const rows=(await q.read('/api/gallery?all_models=true')).items.filter(x=>x.job_id===q.ids[label]);
    q.assert(rows.length===1&&q.images.has(rows[0].refine),'pass job did not produce an owned real pass');
    q.records[label]=rows[0];q.images.add(rows[0].id);resetGallery();
    q.assert(await q.until(()=>!galleryPending&&Object.values(q.records).every(x=>galleryRecords.some(y=>y.id===x.id))),'owned pass cards not loaded');q.mark();
  };
  q.close=async()=>{q.assert(els.refineDialog.open&&!refineSending,'Refine cannot close');els.refineCancel.click();q.assert(await q.until(()=>!els.refineDialog.open&&refineSource===null),'Refine close event did not settle');};
  return true;
})();
