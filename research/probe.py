import sys, os, re
BASE='evidence'
PAT={
 'checkpoint':r'checkpoint|check_point|save_state|load_state|persist|snapshot',
 'human':r'human.?in.?the.?loop|human.?input|approv|reject|interrupt|wait_for|review',
 'route':r'fallback|router|route|failover|retry|timeout|degrad',
 'trace':r'trace|span|observab|opentelemetry|run.?log|execution.?log',
 'local':r'ollama|lm.?studio|llama\.cpp|vllm|local.?model',
 'multi':r'multi.?agent|handoff|hand.?off|supervisor|sub.?agent|subagent|crew|swarm',
}
def probe(name):
    s=name.replace('/','_')
    tree=open(f'{BASE}/tree/{s}.txt',errors='ignore').read().split('\n')
    readme=open(f'{BASE}/readme/{s}.md',errors='ignore').read()
    print(f'\n########## {name}  ({len([t for t in tree if t])} files)')
    for k,p in PAT.items():
        files=[t for t in tree if re.search(p,t,re.I)][:8]
        lines=[l.strip() for l in readme.split('\n') if re.search(p,l,re.I) and len(l.strip())>20][:3]
        print(f'-- {k}: files={files}')
        for l in lines: print('     ·',re.sub(r'\s+',' ',l)[:200])
for n in sys.argv[1:]: probe(n)
