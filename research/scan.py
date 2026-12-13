import json, os, re, glob, sys
BASE='evidence'
def load(p, d=None):
    try: return json.load(open(p))
    except Exception: return d
rows=[]
for rep in sorted(glob.glob(f'{BASE}/raw/*.repo')):
    name=open(rep).read().strip(); slug=os.path.basename(rep)[:-5]
    meta=load(f'{BASE}/raw/{slug}.meta.json',{}) or {}
    rel=load(f'{BASE}/raw/{slug}.release.json',{}) or {}
    head=open(f'{BASE}/raw/{slug}.head').read().strip() if os.path.exists(f'{BASE}/raw/{slug}.head') else ''
    readme=open(f'{BASE}/readme/{slug}.md',errors='ignore').read() if os.path.exists(f'{BASE}/readme/{slug}.md') else ''
    tree=open(f'{BASE}/tree/{slug}.txt',errors='ignore').read().split('\n') if os.path.exists(f'{BASE}/tree/{slug}.txt') else []
    low=(readme+'\n'+'\n'.join(tree[:800])).lower()
    def c(*ks): return sum(low.count(k.lower()) for k in ks)
    lic=(meta.get('license') or {}).get('spdx_id') or 'none'
    rows.append(dict(
      stars=meta.get('stargazers_count',0), name=name, lic=lic, lang=meta.get('language') or '-',
      pushed=(meta.get('pushed_at') or '')[:10], release=(rel.get('tag_name') or '')[:18], rel_date=(rel.get('published_at') or '')[:10],
      head=head[:7], readme_kb=round(len(readme)/1024), files=len([t for t in tree if t]),
      local=c('ollama','lm studio','lmstudio','llama.cpp','llamacpp','vllm','local model'),
      remote=c('openai','anthropic','gemini','openrouter','base_url','base url'),
      route=c('fallback','router','routing','retry','timeout','failover'),
      multi=c('multi-agent','multi agent','handoff','supervisor','subagent','sub-agent','crew','pipeline'),
      trace=c('trace','span','observability','execution log','run log','opentelemetry'),
      resume=c('checkpoint','resume','interrupt','pause','replay','durable'),
      human=c('human-in-the-loop','human in the loop','approval','approve','reject','review'),
    ))
rows.sort(key=lambda r:-r['stars'])
hdr=['stars','name','lic','lang','pushed','release','rel_date','head','readme_kb','files','local','remote','route','multi','trace','resume','human']
print('\t'.join(hdr))
for r in rows: print('\t'.join(str(r[h]) for h in hdr))
