() => {
  const sensitive = /visa\b|work eligibility|permission to work|work rights|pay expectation|wage|ethnicity|disability|protected status|orientation|hispanic|latino|aboriginal|accommodation|clearance|citizenship|diversidade|gênero|raça|deficiência|pretens[aã]o|salário|permissão|sponsor|authori[sz]|work permit|right to work|eligible to work|eligibility to work|immigra|citizen|residency|salary|salario|salarial|remuner|compensa|pay range|expected pay|desired pay|hourly rate|equity expectation|eeo|equal opportunity|demograph|demogr[aá]f|gender|sex\b|sexual|race\b|racial|ethnic|veteran|disabil|discapacidad|religio|nationality|national origin|\bage\b|birth|pronoun|identity|indigenous|lgbt|self.identif|diversity|military|g[eé]nero|raza|etnia|nacionalidad|autoriz|patrocin|permiso de trabajo|sueldo|derecho a trabajar|legally work|legally able|background check|criminal|medical|passport|social security|consent|privacy|captcha/i;
    const text = n => {
    if (!n) return '';
    const copy=n.cloneNode(true);
    copy.querySelectorAll('input,textarea,select,button').forEach(x=>x.remove());
    return copy.textContent.trim();
  };
  const inspect = el => {
    const group = el.closest('fieldset,[role=radiogroup],.application-question,.field,.ashby-application-form-field-entry');
    const label = [...(el.labels || [])].map(text).join(' ') ||
      text(document.getElementById(el.getAttribute('aria-labelledby'))) ||
      el.getAttribute('aria-label') || text(group?.querySelector('label')) || el.placeholder || '';
    const question = text(group?.querySelector('legend,.application-label,.ashby-application-form-question-title'));
    const key = [el.name,el.id].join(' ').replace(/[_-]/g,' ');
    const options = el.options ? [...el.options].map(o=>o.text.trim()) : [];
    const context = [question,label,key,el.placeholder,el.title,el.getAttribute('aria-label'),
      text(el.closest('fieldset')?.querySelector('legend')),text(group?.querySelector('h3,h4')),
      ...options].join(' ');
    const blocked = sensitive.test(context);
    if (blocked) {
      const box = el.getClientRects().length && el.type !== 'radio' ? el : group || el.parentElement;
      box.style.setProperty('border','3px solid #ef4444','important');
      if (!box.dataset.reviewRequired) {
        box.dataset.reviewRequired='true';
        const badge=document.createElement('span');
        badge.textContent='REVISAR MANUALMENTE';
        badge.style.cssText='display:block;background:#991b1b;color:white;padding:4px 8px;font:bold 12px sans-serif;width:fit-content';
        box.before(badge);
      }
    }
    return {label,question,key,options,blocked,required:el.required||el.getAttribute('aria-required')==='true',
      max_length:el.maxLength>0?el.maxLength:null,type:el.type || el.getAttribute('role'),
      name:el.name||'',id:el.id||'', visible:!!el.getClientRects().length,
      occupied:el.disabled || el.readOnly || (el.type==='radio'?el.checked:!!el.value)};
  };
  const selector='input:not([type=hidden],[type=submit],[type=button],[type=reset]),textarea,select,[role=combobox]:not(input),[role=radiogroup]';
  const scan = () => [...document.querySelectorAll(selector)].map(el=>{
    if (!el.dataset.chambaId) el.dataset.chambaId=(crypto.randomUUID?.() || 'field-'+(++window.chambaCounter));
    return {...inspect(el),ref:el.dataset.chambaId};
  });
  if(!window.chambaWatcher){
    window.chambaCounter=0; window.chambaWatcher=new MutationObserver(()=>scan());
    window.chambaWatcher.observe(document.body,{childList:true,subtree:true});
  }
  return scan();
}



