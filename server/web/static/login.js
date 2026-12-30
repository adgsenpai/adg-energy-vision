const f=document.querySelector('form'),err=document.querySelector('.err');
f.addEventListener('submit',async e=>{e.preventDefault();err.textContent='';const b=f.querySelector('button');b.disabled=true;
  try{const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json','X-EnergyVision':'1'},body:JSON.stringify({username:f.username.value.trim(),password:f.password.value})});
    if(r.ok){location.replace('/');return}
    err.textContent=(await r.json()).detail||'Could not sign in.'}catch{err.textContent='No connection to the server.'}
  b.disabled=false});
