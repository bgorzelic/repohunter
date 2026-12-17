/* Follows one real repo through the stack diagram to its verdict. Plays once when the diagram
   comes into view, then on request. Coordinates match /img/repohunter-stack.svg (900 x 1160).
   Results are from the live report service, captured 2026-12-17. */
(function(){
  var root=document.getElementById('trace'); if(!root||!root.querySelector) return;
  var svg=root.querySelector('.tr-overlay'), dot=svg.querySelector('.tr-dot'), trail=svg.querySelector('.tr-trail'),
      score=svg.querySelector('.tr-score'), notes=root.querySelectorAll('.tr-note'),
      picks=root.querySelectorAll('[data-trace]'), live=document.getElementById('rh-live');
  var reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
  var REPOS={
    rtk:{slug:'rtk-ai/rtk',verdict:'GO',score:90,color:'#b8ff3c',out:'M545 732V752H335V780',card:'go',x:312,
      reads:'Last push 2026-12-17. License Apache-2.0. Not archived.',
      why:'Maintained and licensed, so reuse it, pinned to a version.'},
    cm:{slug:'mksglu/context-mode',verdict:'MAYBE',score:86,color:'#fbbf24',out:'M545 732V780',card:'maybe',x:544,
      reads:'Last push 2026-12-17. GitHub can\u2019t identify the license.',
      why:'The score alone would pass. The unidentified license holds it back until you read it.'},
    camelot:{slug:'atlanhq/camelot',verdict:'SKIP',score:53,color:'#fb7185',out:'M545 732V752H755V780',card:'skip',x:742,
      reads:'Last push 2023-01-05. Archived.',
      why:'No fixes or security updates are coming. Build it or pick another.'}
  };
  var run=0;
  function $(k){ return svg.querySelector('[data-stage="'+k+'"]'); }
  function fill(r){
    notes[0].querySelector('p').innerHTML='Your agent is about to install <code>'+r.slug+'</code>.';
    notes[1].querySelector('p').textContent=r.reads;
    notes[2].querySelector('p').innerHTML='<span class="v v-'+r.verdict+'">'+r.verdict+'</span> <b>'+r.score+'/100</b><br>'+r.why;
    score.textContent=r.score+'/100'; score.setAttribute('x',r.x); score.setAttribute('fill',r.color);
    $('verdict').setAttribute('x',{go:240,maybe:450,skip:660}[r.card]);
  }
  function setAll(on,path){
    Array.prototype.forEach.call(notes,function(n){ n.classList.toggle('wait',!on); });
    Array.prototype.forEach.call(svg.querySelectorAll('[data-stage]'),function(s){ s.classList.toggle('on',on&&s.getAttribute('data-stage')==='verdict'); });
    score.classList.toggle('on',on); dot.classList.remove('on'); trail.setAttribute('d',path||'');
    if(path) trail.style.strokeDasharray='none';
  }
  function wait(ms){ return new Promise(function(ok){ setTimeout(ok,ms); }); }
  function ease(t){ return t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2; }
  function travel(d,ms,id){
    return new Promise(function(ok){
      trail.setAttribute('d',d); var len=trail.getTotalLength(), t0=null;
      trail.style.strokeDasharray=len; trail.style.strokeDashoffset=len; dot.classList.add('on');
      requestAnimationFrame(function step(now){
        if(id!==run) return ok();
        if(t0===null) t0=now;
        var p=ease(Math.min(1,(now-t0)/ms)), at=trail.getPointAtLength(len*p);
        trail.style.strokeDashoffset=len*(1-p); dot.setAttribute('cx',at.x); dot.setAttribute('cy',at.y);
        if(now-t0<ms) requestAnimationFrame(step); else ok();
      });
    });
  }
  function stage(k,on){ $(k).classList.toggle('on',on); }
  async function play(key,announce){
    var r=REPOS[key], id=++run;
    Array.prototype.forEach.call(picks,function(b){ b.setAttribute('aria-pressed',String(b.getAttribute('data-trace')===key)); });
    fill(r);
    if(announce&&live) live.textContent=r.slug+': '+r.verdict+', '+r.score+' out of 100. '+r.reads+' '+r.why;
    if(reduced.matches){ svg.style.setProperty('--tr',r.color); setAll(true,r.out); return; }
    svg.style.setProperty('--tr','#38bdf8'); // cyan while checking; the verdict's color arrives with the verdict
    setAll(false);
    var steps=[
      function(){ return travel('M190 221H230',300,id); },
      function(){ stage('agent',true); notes[0].classList.remove('wait'); return wait(420); },
      function(){ return travel('M545 292V322',240,id); },
      function(){ stage('agent',false); stage('ask',true); return wait(220); },
      function(){ return travel('M545 422V470',300,id); },
      function(){ stage('ask',false); stage('evaluate',true); return wait(200); },
      function(){ stage('reads',true); notes[1].classList.remove('wait'); return wait(700); },
      function(){ stage('reads',false); stage('evaluate',false); svg.style.setProperty('--tr',r.color); return travel(r.out,620,id); },
      function(){ stage('verdict',true); score.classList.add('on'); notes[2].classList.remove('wait'); return wait(260); },
      function(){ dot.classList.remove('on'); }
    ];
    for(var i=0;i<steps.length;i++){ await steps[i](); if(id!==run) return; }
  }
  Array.prototype.forEach.call(picks,function(b){ b.addEventListener('click',function(){ play(b.getAttribute('data-trace'),true); }); });
  if(reduced.matches||!('IntersectionObserver' in window)){ play('rtk',false); return; }
  setAll(false);
  var io=new IntersectionObserver(function(es){
    if(es[es.length-1].isIntersecting){ io.disconnect(); if(run===0) play('rtk',false); }
  },{threshold:.45});
  io.observe(root.querySelector('.stackfig'));
})();
