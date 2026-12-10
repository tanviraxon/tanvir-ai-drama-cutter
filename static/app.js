const file=document.getElementById('video'),nameEl=document.getElementById('fileName'),start=document.getElementById('start'),statusEl=document.getElementById('status'),download=document.getElementById('download');
file.addEventListener('change',()=>{nameEl.textContent=file.files[0]?.name||'ভিডিও নির্বাচন করো';download.hidden=true});
function friendlyError(status,text){
  try{const j=JSON.parse(text);return j.detail||j.message||'সার্ভার সমস্যা';}catch{}
  if(status===404)return 'সার্ভার রিস্টার্টের কারণে আপলোড সেশন হারিয়েছে। স্বয়ংক্রিয়ভাবে আবার চেষ্টা করা হচ্ছে।';
  if(status===413)return 'ভিডিওটি সার্ভারের গ্রহণসীমার চেয়ে বড়।';
  if(status===502||status===503||status===504)return 'সার্ভার সাময়িকভাবে রিস্টার্ট/ব্যস্ত। আবার চেষ্টা করা হচ্ছে।';
  return 'সার্ভার থেকে সঠিক উত্তর আসেনি (HTTP '+status+').';
}
async function request(url,options){
  const res=await fetch(url,options);const text=await res.text();
  let data;try{data=JSON.parse(text)}catch{throw new Error(friendlyError(res.status,text))}
  if(!res.ok){const e=new Error(data.detail||data.message||('HTTP '+res.status));e.status=res.status;throw e}
  return data;
}
async function newSession(f){
  const init=new FormData();init.append('filename',f.name);init.append('size',String(f.size));
  return request('/api/uploads',{method:'POST',body:init});
}
async function sendChunk(uploadId,f,index,chunkSize,total){
  const fd=new FormData();fd.append('index',String(index));fd.append('chunk',f.slice(index*chunkSize,Math.min(f.size,(index+1)*chunkSize)),f.name+'.part');
  let last;
  for(let attempt=0;attempt<4;attempt++){
    try{return await request('/api/uploads/'+uploadId+'/chunk',{method:'POST',body:fd})}
    catch(e){last=e;if(e.status===404)throw e;if(attempt===3)throw e;statusEl.textContent='সংযোগ ফিরিয়ে আনার চেষ্টা… '+(index+1)+'/'+total;await new Promise(r=>setTimeout(r,1500*(attempt+1)))}
  }
  throw last;
}
async function uploadWithRecovery(f,minutes){
  const maxSessionRestarts=3;
  for(let recovery=0;recovery<=maxSessionRestarts;recovery++){
    try{
      statusEl.textContent=recovery?'সার্ভার সেশন নতুন করে তৈরি হয়েছে; আপলোড আবার শুরু…':'আপলোড প্রস্তুত হচ্ছে…';
      const session=await newSession(f),chunkSize=session.chunk_size||5*1024*1024,total=Math.ceil(f.size/chunkSize);
      for(let i=0;i<total;i++){
        await sendChunk(session.upload_id,f,i,chunkSize,total);
        statusEl.textContent='ভিডিও আপলোড হচ্ছে… '+Math.round((i+1)/total*100)+'% ('+(i+1)+'/'+total+')'+(recovery?' · পুনরায় আপলোড':'');
      }
      statusEl.textContent='আপলোড সম্পন্ন; প্রসেসিং শুরু হচ্ছে…';
      const done=new FormData();done.append('minutes',String(minutes));done.append('chunks',String(total));
      const job=await request('/api/uploads/'+session.upload_id+'/complete',{method:'POST',body:done});
      return job.id;
    }catch(e){
      if(e.status===404&&recovery<maxSessionRestarts){
        statusEl.textContent='সার্ভার রিস্টার্ট হয়েছে; ভিডিওর আপলোড আবার শুরু হচ্ছে…';
        continue;
      }
      throw e;
    }
  }
  throw new Error('আপলোড সেশন বারবার হারিয়েছে। কিছুক্ষণ পর আবার চেষ্টা করুন।');
}
start.addEventListener('click',async()=>{
 const f=file.files[0];if(!f){statusEl.textContent='আগে একটি ভিডিও নির্বাচন করো';return}
 if(f.size>4*1024**3){statusEl.textContent='ভিডিও ৪ GB-এর বেশি';return}
 const minutes=Number(document.querySelector('input[name="minutes"]:checked').value);
 start.disabled=true;download.hidden=true;
 try{const id=await uploadWithRecovery(f,minutes);poll(id)}
 catch(e){statusEl.textContent='সমস্যা: '+e.message;start.disabled=false}
});
async function poll(id){
 try{
  const j=await request('/api/jobs/'+id);
  statusEl.textContent=j.message||j.status;
  if(j.status==='done'){download.href=j.download;download.hidden=false;statusEl.textContent='সম্পন্ন! আউটপুট: '+j.output_minutes+' মিনিট · ক্লিপ: '+j.clips;start.disabled=false;return}
  if(j.status==='error'){start.disabled=false;return}
  setTimeout(()=>poll(id),5000);
 }catch(e){statusEl.textContent='প্রসেসিং সেশন হারিয়েছে: '+e.message+' · সার্ভার রিস্টার্টে কাজটি মুছে গেছে; ভিডিও আবার আপলোড করতে হবে।';start.disabled=false}
}