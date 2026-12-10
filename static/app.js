const file=document.getElementById('video'),nameEl=document.getElementById('fileName'),start=document.getElementById('start'),statusEl=document.getElementById('status'),download=document.getElementById('download');
file.addEventListener('change',()=>{nameEl.textContent=file.files[0]?.name||'ভিডিও নির্বাচন করো';download.hidden=true});
function friendlyError(status,text){
  try{const j=JSON.parse(text);return j.detail||j.message||'সার্ভার সমস্যা';}catch{}
  if(status===413)return 'ভিডিওটি সার্ভারের একবারে গ্রহণ করার সীমার চেয়ে বড়। আবার চেষ্টা করো; ছোট ছোট অংশে আপলোড করা হবে।';
  if(status===502||status===503||status===504)return 'সার্ভার সাময়িকভাবে ব্যস্ত/বন্ধ। ১ মিনিট পর আবার চেষ্টা করো।';
  return 'সার্ভার থেকে সঠিক উত্তর আসেনি (HTTP '+status+'). ইন্টারনেট ঠিক রেখে আবার চেষ্টা করো।';
}
async function request(url,options){
  const res=await fetch(url,options);const text=await res.text();
  let data;try{data=JSON.parse(text)}catch{throw new Error(friendlyError(res.status,text))}
  if(!res.ok)throw new Error(data.detail||data.message||('HTTP '+res.status));
  return data;
}
start.addEventListener('click',async()=>{
 const f=file.files[0];if(!f){statusEl.textContent='আগে একটি ভিডিও নির্বাচন করো';return}
 if(f.size>4*1024**3){statusEl.textContent='ভিডিও ৪ GB-এর বেশি';return}
 const minutes=Number(document.querySelector('input[name="minutes"]:checked').value);
 start.disabled=true;download.hidden=true;
 try{
  statusEl.textContent='আপলোড প্রস্তুত হচ্ছে…';
  const init=new FormData();init.append('filename',f.name);init.append('size',String(f.size));
  const session=await request('/api/uploads',{method:'POST',body:init});
  const chunkSize=session.chunk_size||5*1024*1024,total=Math.ceil(f.size/chunkSize);
  for(let i=0;i<total;i++){
   const fd=new FormData();fd.append('index',String(i));fd.append('chunk',f.slice(i*chunkSize,Math.min(f.size,(i+1)*chunkSize)),f.name+'.part');
   await request('/api/uploads/'+session.upload_id+'/chunk',{method:'POST',body:fd});
   statusEl.textContent='ভিডিও আপলোড হচ্ছে… '+Math.round((i+1)/total*100)+'% ('+(i+1)+'/'+total+')';
  }
  statusEl.textContent='আপলোড সম্পন্ন; প্রসেসিং শুরু হচ্ছে…';
  const done=new FormData();done.append('minutes',String(minutes));done.append('chunks',String(total));
  const job=await request('/api/uploads/'+session.upload_id+'/complete',{method:'POST',body:done});
  poll(job.id);
 }catch(e){statusEl.textContent='সমস্যা: '+e.message;start.disabled=false}
});
async function poll(id){
 try{
  const j=await request('/api/jobs/'+id);
  statusEl.textContent=j.message||j.status;
  if(j.status==='done'){download.href=j.download;download.hidden=false;statusEl.textContent='সম্পন্ন! আউটপুট: '+j.output_minutes+' মিনিট · ক্লিপ: '+j.clips;start.disabled=false;return}
  if(j.status==='error'){start.disabled=false;return}
  setTimeout(()=>poll(id),5000);
 }catch(e){statusEl.textContent='সমস্যা: '+e.message;start.disabled=false}
}