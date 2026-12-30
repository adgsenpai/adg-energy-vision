// Shows the download link if this server has the app, but not inside the app itself.
if(!/; wv\)/.test(navigator.userAgent))fetch('/download/energy-vision.apk',{method:'HEAD'}).then(r=>{if(r.ok)for(const a of document.querySelectorAll('.apk'))a.hidden=false}).catch(()=>{});
