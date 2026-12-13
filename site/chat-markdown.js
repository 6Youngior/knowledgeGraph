/* CommonMark/GFM via Marked. Only sanitized nodes enter the live DOM. */
(() => {
  "use strict";
  const renderer = {
    html: () => "",
    // Keep images inert until their destinations have been checked. Do not insert
    // live src/srcset even into a detached document.
    image: ({href, text}) => {
      const encode = value => String(value).replace(/[&<>"']/g,
        ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
      return '<span data-markdown-image="' + encode(href) + '">' + encode(text) + '</span>';
    }
  };
  const engine = window.marked && new window.marked.Marked({gfm:true,breaks:true},{renderer});
  const sanitize = {
    RETURN_DOM_FRAGMENT:true, ALLOW_DATA_ATTR:false, ALLOW_ARIA_ATTR:false,
    ALLOWED_TAGS:["a","blockquote","br","code","del","em","h1","h2","h3","h4","h5","h6","hr","input","li","ol","p","pre","span","strong","table","tbody","td","th","thead","tr","ul"],
    ALLOWED_ATTR:["href","title","start","align","class","type","checked","disabled","data-markdown-image"]
  };
  function webURL(raw) {
    try {
      const url=new URL(raw,location.href);
      return ["http:","https:"].includes(url.protocol) && !url.username && !url.password ? url : null;
    } catch { return null; }
  }
  function outbound(a,url) {
    a.href=url.href;
    a.target="_blank";
    a.rel="noopener noreferrer";
    a.referrerPolicy="no-referrer";
  }
  function render(text) {
    const host=document.createElement("div");
    host.className="research-answer formatted markdown-answer";
    try {
      if (!engine || !window.DOMPurify?.isSupported) throw Error("Renderer unavailable");
      const fragment=window.DOMPurify.sanitize(engine.parse(text),sanitize);
      for (const a of fragment.querySelectorAll("a")) {
        const href=a.getAttribute("href"), url=href && webURL(href);
        if (!url) a.replaceWith(...a.childNodes);
        else if (url.origin!==location.origin) outbound(a,url);
        else a.href=url.href;
      }
      for (const node of fragment.querySelectorAll("[data-markdown-image]")) {
        const url=webURL(node.getAttribute("data-markdown-image")), alt=node.textContent;
        if (url?.origin===location.origin && !url.search &&
            /^\/static\/img\/[\w/-]+\.(?:avif|gif|jpe?g|png|webp)$/i.test(url.pathname)) {
          const img=document.createElement("img");
          img.alt=alt; img.loading="lazy"; img.decoding="async"; img.src=url.pathname;
          node.replaceWith(img);
        } else if (url && url.origin!==location.origin) {
          const link=document.createElement("a");
          outbound(link,url); link.textContent=alt ? "查看图片："+alt : "查看外部图片";
          node.replaceWith(link);
        } else node.replaceWith(alt);
      }
      for (const table of fragment.querySelectorAll("table")) {
        const wrapper=document.createElement("div");
        wrapper.className="data-scroll markdown-table";
        wrapper.tabIndex=0; wrapper.setAttribute("role","region"); wrapper.setAttribute("aria-label","回答中的表格");
        table.className="study-table";
        table.querySelectorAll("th").forEach(th=>th.scope="col");
        table.before(wrapper); wrapper.append(table);
      }
      for (const pre of fragment.querySelectorAll("pre")) {
        pre.tabIndex=0;
        const code=pre.querySelector("code");
        if (!code) continue;
        const box=document.createElement("div"), bar=document.createElement("div");
        const lang=document.createElement("span"), copy=document.createElement("button");
        box.className="markdown-code"; bar.className="markdown-codebar";
        lang.textContent=code.className.match(/^language-([\w#+.-]{1,34})$/)?.[1] || "代码";
        copy.type="button"; copy.textContent="复制代码";
        copy.addEventListener("click",async()=>{
          try { await navigator.clipboard.writeText(code.textContent); copy.textContent="已复制"; }
          catch { copy.textContent="无法复制，请手动选取"; }
          setTimeout(()=>copy.textContent="复制代码",1800);
        });
        bar.append(lang,copy);
        pre.before(box); box.append(bar,pre);
      }
      host.append(fragment);
    } catch {
      // Fail closed: plain text is still readable without a renderer.
      host.classList.remove("markdown-answer");
      host.textContent=text;
    }
    return host;
  }
  window.FinMarkdown=Object.freeze({render});
})();
