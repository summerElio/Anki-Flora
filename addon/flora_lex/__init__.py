from aqt import mw,gui_hooks as h
from aqt.reviewer import Reviewer,ReviewerBottomBar
from aqt.utils import tooltip
import random,re,time
_RE_TAG=re.compile(r'<[^>]*>')
_RE_LATIN2=re.compile(r'[A-Za-z]{2,}')
_RE_PART_PAREN=re.compile(r'([A-Za-z -]+)（([^）]+)）')
_RE_PART_LATIN=re.compile(r'[A-Za-z][A-Za-z -]*')
_RE_BOLD=re.compile(r'<b>(.*?)</b>',re.S)
_RE_SENSE_NUM=re.compile(r'(<article>\s*<strong>\d+)\s+')
_RE_SENSE_FRAME=re.compile(r'(<article>\s*<strong>.*?</strong>)(<small>.*?</small>)')
_RE_H2=re.compile(r'<h2>(.*?)</h2>')
_RE_BQ=re.compile(r'<blockquote>(.*?)<footer>(.*?)</footer>\s*</blockquote>',re.S)
from html import escape
tests={
'accommodate':('容纳、满足需求、安排住宿、适应','接管、承担责任、接手工作、收购','安排、整理文件、筹备活动、编曲','承担、支付费用、覆盖范围、报道'),
'qualify':('给说法加上限定','撤回原来的说法','证实某项判断','重申原有观点'),
'mitigate':('减轻、缓和','避免、防止','消除、根除','抵消、补偿'),
'tenuous':('薄弱的、牵强的、脆弱的','暂时的、初步的、试探性的','隐晦的、含蓄的、不明说的','间接的、次要的、附带的'),
'concession':('让步、特许经营权、承认、票价优惠','豁免、免税权、例外、费用减免','补偿、赔偿金、报酬、津贴','承诺、保证书、担保、保修期'),
'preclude':('使不可能、排除','拖延、推迟','妨碍、拖慢','劝阻、告诫'),
'discrepancy':('本应一致却有出入','不同立场间的分歧','数据中缺失的部分','统计中的随机波动'),
'equivocal':('模棱两可的、难下定论的','自相矛盾的、前后不一的','初步的、尚待确认的','含蓄的、委婉表达的'),
'rule out':('排除某种可能或方案','制定规则或标准','裁定争议或纠纷','找出原因或答案'),
'on the fence':('犹豫不决、暂不表态','打消念头、放弃计划','固执己见、拒绝让步','左右逢源、两边讨好')}
from pathlib import Path
import json
library=Path(__file__).resolve().with_name('book500.json')
extra=json.loads(library.read_text('utf8')) if library.exists() else {}
tests.update({w:x['options'] for w,x in extra.items()})
mnemonic_path=Path(__file__).resolve().with_name('mnemonic.json')
mnemonics=json.loads(mnemonic_path.read_text('utf8')) if mnemonic_path.exists() else {}
lex100_path=Path(__file__).resolve().with_name('lex100.json')
lex100=json.loads(lex100_path.read_text('utf8')) if lex100_path.exists() else {}
if 'yield' in lex100:
 tests['yield']=[lex100['yield']['zh'],*tests['yield'][1:]]
rank_path=lex100_path.with_name('sense_rank.json')
sense_ranks=json.loads(rank_path.read_text('utf8')) if rank_path.exists() else {}

def active(c):
 return c and c.note_type()['name'].startswith('Lexicon ·') and c.note()['Word'] in tests

def ensure_native_steps(col):
 if not col or col.get_config('floraStepsMigrated',False):return False
 root=col.decks.id_for_name('每日学习')
 if not root:return False
 changed=False
 seen=set()
 deck_ids=[root]+[x.id for x in col.decks.all_names_and_ids() if x.name.startswith('每日学习::') and not col.decks.get(x.id)['dyn']]
 for did in deck_ids:
  cfg=col.decks.config_dict_for_deck_id(did)
  cid=cfg['id']
  if cid in seen:continue
  seen.add(cid)
  delays=cfg.get('new',{}).get('delays',[])
  if len(delays)>1:
   cfg['new']['delays']=[10.0]
   col.decks.update_config(cfg)
   changed=True
 col.set_config('floraStepsMigrated',True)
 return changed

def learn_states():
 return mw.pm.profile.setdefault('floraLearnState',{})

def learn_state_raw(cid):
 return learn_states().get(str(cid))

def recent_history_list():
 return mw.pm.profile.setdefault('floraRecentHistory',[])

def record_turn(cid,now=None):
 ts=time.time() if now is None else now
 day=int(mw.col.sched.today)
 practice_budget()['normal']+=1
 hist=recent_history_list()
 hist.append({'cid':int(cid),'ts':ts,'day':day})
 if len(hist)>40:del hist[:-40]

def ensure_learn_state(c,now=None):
 ts=time.time() if now is None else now
 states=learn_states()
 key=str(c.id)
 st=states.get(key)
 if st is None:
  if c.type==1:
   init_stage={3:1,2:2,1:3}.get(c.left%1000,3)
   st={'stage':init_stage,'day':int(mw.col.sched.today),'first_ts':ts,'last_ts':ts,
       'r1_views':0,'r1_last':'','r2_done':init_stage>=3,
       'r2_first_total':0,'r2_first_correct':0,'r2_first_rate':None,
       'r2_errors':0,'r2_weak_senses':[],'r2_retry':False,'r2_attempted':False,
       'graded':init_stage>=3,'legacy':True,'graduated':False}
  else:
   st={'stage':1,'day':int(mw.col.sched.today),'first_ts':ts,'last_ts':ts,
       'r1_views':0,'r1_last':'','r2_done':False,
       'r2_first_total':0,'r2_first_correct':0,'r2_first_rate':None,
       'r2_errors':0,'r2_weak_senses':[],'r2_retry':False,'r2_attempted':False,
       'graded':False,'legacy':False,'graduated':False}
  states[key]=st
 return st

def prune_learn_states(col):
 states=learn_states()
 if not states:return
 today=int(col.sched.today)
 dirty=False
 for key in list(states.keys()):
  st=states[key]
  if st.get('graduated') and int(st.get('day',today))<today:
   del states[key];dirty=True;continue
  try:
   card=col.get_card(int(key))
  except Exception:
   del states[key];dirty=True;continue
  if card.queue<0:
   del states[key];dirty=True;continue
  if card.type>=2 and not st.get('graduated'):
   if int(st.get('day',today))<today:
    del states[key];dirty=True
   else:
    st['graduated']=True;dirty=True
 if dirty:mw.pm.save()

def step(c):
 if c.type in (2,3):return 4
 st=learn_state_raw(c.id)
 if st:
  if c.type==1 and st.get('graded'):return 3
  if not st.get('graduated'):return int(st.get('stage',1))
 if c.type==0:return 1
 if c.type==1:return {3:1,2:2,1:3}.get(c.left%1000,3)
 return 4
def quick_senses(word):
 result={}
 for i,s in enumerate(lex100.get(word,{}).get('senses',[])):
  rank=sense_ranks.get(word,{}).get(f"{i}|{s['zh']}")
  if rank and abs(rank)<2:continue
  key=s['pos']+'|'+s['zh']
  if key in result:key+='|'+s['frame']
  result[key]=s
 return result

def quick_phrase(word,s):
 parts=s['example']['segments']
 marked=[i for i,(_,tag) in enumerate(parts) if tag in ('c','t')]
 lo,hi=min(marked),max(marked)
 phrase=''.join(a for a,t in parts[lo:hi+1]).strip().rstrip('.,;:')
 target=next(a.strip() for a,t in parts if t=='t')
 if word=='provision':
  phrase={'提供、供应':'the provision of school meals','条款、规定':'a legal provision','准备、预备措施':'make provision for retirement'}.get(s['zh'],phrase)
 elif re.search(r"\b(of|for|to|from|with|by|as|in|on|into|at|about|against|the|a|an|and|their|its)$",phrase,re.I) and hi+1<len(parts):
  stem=phrase.rsplit(' ',1)[0]
  if len(stem.split())>=2 and target in stem and stem.split()[0].lower() not in ('is','be','are','was','the','an','a','in','on','of'):
   phrase=stem
  else:
   tail=re.split(r'[,.;:!?]|\s+(?:and|but|when|after|before|with|by|to|from|in|for|at|on|over|toward|next|last|that|which|who|of)\s+',parts[hi+1][0].strip(),maxsplit=1)[0].split()
   if tail:phrase+=' '+' '.join(tail[:4])
 elif len(phrase.split())==1:
  phrase=' '.join(''.join(a for a,t in parts).split()[:7]).strip('.,')
  if target not in phrase:phrase=s['frame']
 if phrase.endswith((' of the',' in the',' on the',' for the',' to the')):
  phrase=phrase.rsplit(' ',2)[0]
 replacements={
  'classified anyone working fewer than 30 hours a week as a part-time worker':'classified as part-time',
  'interests of the US and those of the islanders may not coincide':'our interests coincide',
  'his constituents that he would continue to represent':'represent his constituents',
  'a microcosm of all American culture during':'a microcosm of American culture',
  'deliberated over':'deliberated over the proposal',
  'displaced by natural gas as a':'displaced by natural gas',
  'A large proportion of our income goes':'a large proportion of income',
  'showed a clear preference for printed books over':'a preference for printed books',
  'the modern equivalent of a pocket encyclopedia':'the modern equivalent',
  'a cheaper alternative to the morning flight':'a cheaper alternative',
  'in her capacity as chief legal adviser':'in her capacity as adviser',
  'take the freedom to travel for granted':'take freedom for granted',
  'a sharp decline in local bee populations':'a sharp decline',
  'put my own minor worries into perspective':'put things into perspective',
  'condemned many rural families to a life of poverty':'condemned families to poverty',
  'rose, whereas rail fares stayed the same':'prices rose, whereas wages fell',
 }
 replacements.update({
 'assumed that':'assumed that he was guilty','maintained that':'maintained that she was innocent',
 'demonstrated how':'demonstrated how to weld','demonstrate that':'demonstrate that it works',
 'acknowledged that':'acknowledged that he was wrong','established herself':'established herself as an expert',
 'no substitute':'no substitute for experience','substitute for the professor during her':'substitute for the professor',
 'be objective':'be objective when judging','gives preference':'gives preference to locals',
 'a valid reason for delaying the vote':'a valid reason','is not consistent with his earlier statement':'consistent with his statement',
 'a conventional approach to grammar teaching':'a conventional approach','the tension between privacy and public safety':'tension between rival groups',
 'results indicate that':'results indicate a decline','became apparent that':'the problem became apparent',
 'took it for granted that':'took it for granted','on the assumption that':'on the assumption of success',
 'based on the premise that':'based on a false premise','insisted that':'insisted that he was right',
 'reinforced our belief that':'reinforced our belief','contend that':'contend that it is unfair',
 'conceded that':'conceded that she was right','a misconception that':'a common misconception',
 'It is conceivable that':'a conceivable outcome','cleverly deduced that':'cleverly deduced the answer',
 'insinuate that':'insinuate that he cheated',
 
 })
 phrase=replacements.get(phrase,phrase).removesuffix(' over')
 return phrase,target

def quick_options(word,s):
 answer=s['zh']
 options=[answer]
 meanings=[x['zh'] for x in lex100[word]['senses']]
 def tokens(value):
  return {v.strip() for v in re.split('[、；，,;/（）]',value) if v.strip()}
 excluded=set().union(*(tokens(x) for x in meanings))
 siblings=[x['zh'] for x in lex100[word]['senses'] if x['zh']!=answer and x['pos']==s['pos']
             and not any(a in b or b in a for a in tokens(answer) for b in tokens(x['zh']))]
 if siblings:
  options.append(random.choice(siblings))
 distractors=list(tests[word][1:])
 random.shuffle(distractors)
 for choice in distractors+['改善、提高','区域、范围','限制、约束','证据、证明','测量、评估','原因、起因','设备、器材','转移、转让']:
  candidate='、'.join(re.split('[、；，,;/]',choice)[:2])
  if any(a in b or b in a for a in tokens(candidate) for b in excluded):continue
  options.append(candidate)
  excluded.update(tokens(candidate))
  if len(options)==4:break
 return options

def quick_record(c):
 return mw.pm.profile.setdefault('floraSenseQuiz',{}).setdefault(str(c.id),{'stats':{}})

def practice_budget():
 day=int(mw.col.sched.today)
 budget=mw.pm.profile.get('floraPracticeBudget')
 if not budget or budget['day']!=day:
  # Credit earlier standard reviews on upgrade. Local quiz turns start counting here.
  start=max((mw.col.sched.day_cutoff-86400)*1000,mw.col.get_config('floraPlanStart',0))
  ids=','.join(str(x.id) for x in books())
  normal=mw.col.db.scalar(f"""select count(*) from revlog r join cards c on c.id=r.cid
   where r.id>=? and r.ease>0 and c.did in ({ids})""",start) if ids else 0
  budget={'day':day,'normal':normal,'extra':0}
  mw.pm.profile['floraPracticeBudget']=budget
 return budget

def sense_weight(stat):
 # Old weak scores represent unresolved errors, each worth two points.
 return stat.get('weight',min(10,2*stat.get('weak',0)))

def practice_count(stat,day):
 return stat.get('practice_count',0) if stat.get('practice_day')==day else 0

def update_weight(stat,outcome,now,*,hinted=False,extra=False):
 day=int(mw.col.sched.today)
 previous=sense_weight(stat)
 count=practice_count(stat,day)
 if outcome in ('wrong','unknown'):
  change=2
 elif outcome=='hard':
  change=1
 elif hinted or ('failed_at' in stat and now-stat['failed_at']<900):
  change=0
 else:
  change=-3 if stat.get('weight_day',day)<day else -1
 weight=max(0,min(10,previous+change))
 stat.update(weight=weight,weight_day=day)
 if change>0:stat['failed_at']=now
 if extra:
  count+=1
  stat.update(practice_day=day,practice_count=count,practice_last=outcome,practice_time=now)
  practice_budget()['extra']+=1
 # One pending appointment per sense. A regular test also satisfies an overdue appointment.
 stat.pop('practice_due',None)
 if weight>=9:
  stat['priority_day']=day+1
 elif stat.get('priority_day',day+1)<=day or weight<3:
  stat.pop('priority_day',None)
 if weight>=3 and count==0:
  stat['practice_due']=now+900
 elif count==1 and weight>=3 and max(previous,weight)>=6:
  stat['practice_due']=now+3600

def due_practice(col,now):
 budget=practice_budget()
 if budget['extra']>=budget['normal']*15//100:return None
 day=budget['day']
 candidates=[]
 known=set(col.get_config('floraKnownCards',[]))
 for cid,record in mw.pm.profile.get('floraSenseQuiz',{}).items():
  if int(cid) in known:continue
  for key,stat in record.get('stats',{}).items():
   weight=sense_weight(stat)
   if weight<3 or practice_count(stat,day)>=2:continue
   due=stat.get('practice_due')
   if 'weight' not in stat and stat.get('time'):due=stat['time']+900
   priority=stat.get('priority_day',day+1)<=day
   if not priority and (not due or due>now):continue
   if now-max(stat.get('time',0),stat.get('practice_time',0),stat.get('failed_at',0))<900:continue
   candidates.append((not priority,-weight,due or 0,int(cid),key))
 if not candidates:return None
 # Only graduated cards without an ordinary review due today need a separate quiz.
 ids=','.join(str(cid) for cid in {item[3] for item in candidates})
 decks=','.join(str(x.id) for x in books())
 if not decks:return None
 eligible=set(col.db.list(f"""select id from cards where id in ({ids}) and did in ({decks})
  and type=2 and queue=2 and due>?""",day))
 for _,_,_,cid,key in sorted(candidates):
  if cid not in eligible:continue
  card=col.get_card(cid)
  if not active(card):continue
  senses=quick_senses(card.note()['Word'])
  if key in senses or (not senses and key=='__default__'):return card,key
 return None

def quick_queue(c):
 word=c.note()['Word']
 senses=quick_senses(word)
 rec=quick_record(c)
 i=step(c)
 cycle=f'{c.reps}/{c.type}/{c.left}/s{i}'
 legacy_cycle=f'{c.reps}/{c.type}/{c.left}'
 if rec.get('cycle')!=cycle:
  if i==2 and rec.get('cycle')==legacy_cycle:
   rec['cycle']=cycle
   rec.setdefault('passed',[])
   rec.setdefault('retry',[])
   rec.setdefault('attempted',[])
   rec.setdefault('first_correct_keys',[])
   rec.setdefault('session_errors',0)
   rec.setdefault('weak_senses',[])
   rec.setdefault('first_accuracy',None)
  else:
   rec.update(cycle=cycle,passed=[],retry=[],last=0,attempted=[],first_correct_keys=[],session_errors=0,weak_senses=[],first_accuracy=None)
   if i==4 and senses:
    def priority(key):
     stat=rec['stats'].get(key,{})
     weak=sense_weight(stat)
     errs=stat.get('wrong',0)+stat.get('unknown',0)
     fa=stat.get('first_attempts',0)
     fc=stat.get('first_correct',0)
     rate=(fc/fa) if fa else 1.0
     return (0 if weak>0 else 1,-weak,-errs,rate,stat.get('correct',0),stat.get('time',0))
    rec['review']=[min(senses,key=priority)]
 keys=rec.get('review',[]) if i==4 else list(senses)
 remaining=[k for k in keys if k in senses and k not in rec['passed']]
 return sorted(remaining,key=lambda k:(k in rec['retry'],rec['stats'].get(k,{}).get('time',0)))

def quick_html(c,top):
 r=mw.reviewer
 word=c.note()['Word']
 practice=getattr(r,'lex_practice',None)
 keys=[practice] if practice else quick_queue(c)
 rec=quick_record(c)
 restored=getattr(r,'lex_restore_sense',None)
 key=restored if restored in keys else keys[0]
 r.lex_restore_sense=None
 sense=quick_senses(word).get(key)
 if sense:
  phrase,target=quick_phrase(word,sense)
  if practice and sense_weight(rec['stats'][key])>=6:
   phrase=''.join(part for part,tag in sense['example']['segments'])
  opts=quick_options(word,sense)
 else:
  phrase=word
  opts=tests[word]
 r.lex_quiz=(c,key,opts)
 r.lex_choices=random.sample(range(4),4)
 targets=[a.strip() for a,tag in sense['example']['segments'] if tag=='t' and a.strip()] if sense else [word]
 pattern=r'(?<![A-Za-z])(?:'+'|'.join(re.escape(t) for t in targets)+r')(?![A-Za-z])'
 phrase=re.sub(pattern,lambda m:'<b style="color:#1765c2">'+escape(m[0])+'</b>',escape(phrase),flags=re.I)
 heading=top.split('<header')[0]
 if practice:
  progress='选择语境中的含义' if sense else '选择单词或短语的含义'
 else:
  total=len(keys)+len(rec['passed'])
  progress=f'义项已通过 {len(rec["passed"])}/{total}'
  if key in rec.get('retry',[]) or sense_weight(rec['stats'].get(key,{}))>0:
   progress+='　·　<span style="color:#b2431d;font-weight:600">薄弱义项强化</span>'
 return (heading+f'<header><div style="font-size:16px">{progress}</div>'
  +f'<div style="font:600 34px/1.5 Segoe UI;color:#bd3442;margin:14px">{phrase}</div></header>'
  +'<nav class="grid">'+''.join(btn(c,'pick'+str(j),'ABCD'[k]+'　'+escape(opts[j])) for k,j in enumerate(r.lex_choices))
  +'</nav></main>'+floating(c,question=True))

def quick_answer(r,c,k):
 _,key,opts=r.lex_quiz
 save_quiz_undo(r,c,key)
 r.lex_quiz=None
 r.lex_busy=True
 rec=quick_record(c)
 now=time.time()
 cur_step=step(c)
 stat=rec['stats'].setdefault(key,{'correct':0,'wrong':0,'unknown':0})
 outcome='correct' if k=='pick0' else 'unknown' if k=='answer' else 'wrong'
 practice=getattr(r,'lex_practice',None)
 hinted=getattr(r,'lex_hint',False) or (not practice and key in rec.get('retry',[]))
 grade=getattr(r,'lex_review_grade',None)
 signal=outcome
 if not practice and grade and key not in rec.get('attempted',[]) and outcome=='correct':
  if grade==2:signal='hard'
  elif grade==1:signal='unknown'
 update_weight(stat,signal,now,hinted=hinted,extra=bool(practice))
 if not practice:
  pending=record_quiz_result(c,rec,key,stat,outcome,cur_step,now)
 mw.pm.save()
 delay=380
 if outcome=='correct':banner('正确 · '+opts[0],delay)
 def advance():
  if mw.state!='review' or r.card is not c or not r.lex_busy:return
  r.lex_busy=False
  if practice or cur_step==2:
   r.nextCard()
  elif pending:
   r._showQuestion()
  else:
   undo_history(r)[-1]['final']=True
   r.state='answer'
   r._answerCard(getattr(r,'lex_review_grade',None) or 3)
 if outcome=='correct':
  QTimer.singleShot(delay,advance)
 else:
  r.lex_detail_continue=advance
  open_detail(r,c,'不会' if outcome=='unknown' else '答错',opts[0])

def record_quiz_result(c,rec,key,stat,outcome,cur_step,now):
 stat[outcome]=stat.get(outcome,0)+1
 stat['errors']=stat.get('wrong',0)+stat.get('unknown',0)
 stat.update(time=now,last=outcome)
 rec['last']=now
 attempted=rec.setdefault('attempted',[])
 first_ok=rec.setdefault('first_correct_keys',[])
 weak_list=rec.setdefault('weak_senses',[])
 if key not in attempted:
  attempted.append(key)
  stat['first_attempts']=stat.get('first_attempts',0)+1
  stat.setdefault('first_correct',0)
  if outcome=='correct':
   stat['first_correct']=stat.get('first_correct',0)+1
   if key not in first_ok:first_ok.append(key)
 rec['first_accuracy']=round(len(first_ok)/len(attempted),4) if attempted else None
 if outcome=='correct':
  if key in rec.get('retry',[]):
   stat['reinforced']=stat.get('reinforced',0)+1
  else:
   stat['weak']=max(0,stat.get('weak',0)-1)
  if key not in rec['passed']:rec['passed'].append(key)
 else:
  rec['session_errors']=rec.get('session_errors',0)+1
  stat['weak']=min(3,stat.get('weak',0)+1)
  if key not in weak_list:weak_list.append(key)
  if key not in rec['retry']:rec['retry'].append(key)
 record_turn(c.id,now)
 pending=quick_queue(c)
 if cur_step==2:
  st=ensure_learn_state(c,now)
  st['last_ts']=now
  st['r2_first_total']=len(attempted)
  st['r2_first_correct']=len(first_ok)
  st['r2_first_rate']=rec['first_accuracy']
  st['r2_errors']=rec.get('session_errors',0)
  st['r2_weak_senses']=list(weak_list)
  if not pending:
   st['stage']=3
   st['r2_done']=True
 return pending

def open_detail(r,c,result='',answer=''):
 if getattr(r,'lex_detail_open',False):return
 r.lex_detail_open=True
 if not result:r.lex_hint=True
 top=r.lex_detail_top
 n=c.note()
 if result:
  summary='<div role="status" style="padding:12px 16px;background:#fff1df;border-radius:12px;margin:8px 0 18px;color:#794215;font-size:19px"><strong>'+escape(result)+' · '+escape(answer)+'</strong>　稍后再练</div>'
  top=top+summary
 html=spread(c,n,top)
 command=btn(c,'detailcontinue','继续学习') if result else btn(c,'detail','返回原题')
 html=html.replace('</main>','<div style="text-align:center;margin:24px auto 80px">'+command+'</div></main>')
 mw.web.eval("""(()=>{const current=document.querySelector('#qa main')||document.querySelector('main');
 if(!current)return;
 current.id='lexQuestionMain';current.hidden=true;
 const holder=document.createElement('div');holder.id='lexDetailView';holder.innerHTML="""+json.dumps(html)+""";
 current.after(holder);
 const bar=document.getElementById('lexFloat');if(bar){
 bar.dataset.detail='1';const control=bar.querySelector('[data-cmd=detail]');
 if(control){control.hidden="""+json.dumps(bool(result))+""";control.textContent='返回原题';}
 const next=bar.querySelector('[data-cmd=detailcontinue]');if(next)next.hidden="""+json.dumps(not bool(result))+""";
 }
 window.scrollTo(0,0);})()""")
 
def close_detail(r):
 r.lex_detail_open=False
 mw.web.eval("""(()=>{document.getElementById('lexDetailView')?.remove();const main=document.getElementById('lexQuestionMain');
 if(main){main.hidden=false;main.removeAttribute('id');}const bar=document.getElementById('lexFloat');
 if(bar){delete bar.dataset.detail;const control=bar.querySelector('[data-cmd=detail]');
 if(control){control.hidden=false;control.textContent='详细释义';}
 const next=bar.querySelector('[data-cmd=detailcontinue]');if(next)next.hidden=true;}
 window.scrollTo(0,0);})()""")

def btn(c,k,t,cl=''):
 return f"""<button class="{cl}" data-cmd="{k}" onclick="pycmd('lex:{c.id}:{k}')">{t}</button>"""
def render(s,c,ctx):
 # Anki builds the new question before reviewer_did_show_question runs.
 # Clear the previous answer before choosing any buttons, including on undo.
 if ctx=='reviewQuestion':
  reset(c)
  r=mw.reviewer
  r.lex_busy=False
  r.lex_quiz=None
  r.lex_detail_open=False
  r.lex_detail_continue=None
  if getattr(r,'lex_review_card_id',None)!=c.id:
   r.lex_review_grade=None
   r.lex_review_card_id=None
 if not active(c) or ctx not in ('reviewQuestion','reviewAnswer'):return s
 return card_body(s,c,ctx)+rail(c)
def card_body(s,c,ctx):
 if not active(c) or ctx not in ('reviewQuestion','reviewAnswer'):return s
 n=c.note();w=n['Word'];opts=tests[w];i=step(c)
 kind={'qualify':'熟词僻义','rule out':'PV 短语动词 · out 是小品词','on the fence':'PP 介词短语 · on 是介词 · 习语'}.get(w,extra.get(w,{}).get('kind','单词'))
 stage=['','01　初识','02　快速选义','03　主动回忆','间隔复习'][i]
 practice=getattr(mw.reviewer,'lex_practice',None)
 if practice:stage='错题强化'
 badge=escape(getattr(mw.reviewer,'lex_group',''))
 bar=f'<div class="stage">{badge}　 ·　{stage}　 ·　{kind}</div>'
 top=s.split('</header>')[0].replace('<main>','<main>'+bar)+'</header>'
 mw.reviewer.lex_detail_top=top
 if practice and ctx=='reviewQuestion':return quick_html(c,top)
 if ctx=='reviewQuestion' and (i==2 or (i==4 and getattr(mw.reviewer,'lex_review_grade',None))) and quick_senses(w):
  if quick_queue(c):return quick_html(c,top)
  r=mw.reviewer
  def finish_quiz():
   if mw.state=='review' and r.card is c and r.state=='question':
    if i==2:
     now=time.time()
     st=ensure_learn_state(c,now)
     st['stage']=3
     st['r2_done']=True
     st['last_ts']=now
     record_turn(c.id,now)
     mw.pm.save()
     r.nextCard()
    else:
     r.state='answer'
     r._answerCard(r.lex_review_grade or 3)
  QTimer.singleShot(0,finish_quiz)
  return top+'</main>'
 if ctx=='reviewAnswer' or i==1:
  return spread(c,n,top)+floating(c,question=ctx=='reviewQuestion')
 s=top
 if i!=2 and w=='qualify':q='Let me qualify my earlier remarks.';s+='<article><em>'+re.sub(re.escape(w),lambda m:'<b>'+m[0]+'</b>',q,flags=re.I)+'</em></article>'
 if i==2:
  nums=random.sample(range(4),4);mw.reviewer.lex_choices=nums
  s+='<nav class="grid">'+''.join(btn(c,'pick'+str(j),'ABCD'[k]+'　'+escape(opts[j])) for k,j in enumerate(nums))+'</nav>'
 elif i!=3:s+='<p class="hint">先回想含义，再核对答案。</p>'
 return s+'</main>'+floating(c,question=True)
def message(handled,msg,ctx):
 if not msg.startswith('lex:'):return handled
 r=mw.reviewer;c=r.card
 if (ctx is not r and not isinstance(ctx,ReviewerBottomBar)) or mw.state!='review' or not active(c):return (True,None)
 _,cid,k=msg.split(':')
 if str(c.id)!=cid:return (True,None)
 if k=='undo':backtrack();return (True,None)
 if k=='detailcontinue':
  advance=getattr(r,'lex_detail_continue',None)
  if getattr(r,'lex_detail_open',False) and advance:
   r.lex_detail_continue=None
   close_detail(r)
   advance()
  return (True,None)
 if k=='detail':
  if getattr(r,'lex_detail_open',False):
   if not getattr(r,'lex_detail_continue',None):close_detail(r)
  elif not getattr(r,'lex_busy',False) and r.state=='question' and step(c)!=1:
   open_detail(r,c)
  return (True,None)

 if k=='mic':mic_toggle();return (True,None)
 if k=='favorite':
  toggle(c);feedback(c,star(c));return (True,None)
 if k.startswith('float,'):
  vals=k.split(',')[1:]
  if len(vals)==4 and all(v.isdigit() and len(v)<=3 for v in vals):
   mw.pm.profile['lexFloat']=[min(hi,max(lo,int(v))) for v,lo,hi in zip(vals,[0,0,65,10],[100,100,200,100])]
   mw.pm.save()
  return (True,None)
 if k in ('bigger','smaller','reset'):
  level=100 if k=='reset' else max(70,min(160,scale()+(10 if k=='bigger' else -10)))
  mw.pm.profile['lexScale']=level
  mw.pm.save()
  mw.web.setZoomFactor(level/100)
  mw.web.eval("document.getElementById('lexZoomValue')?.replaceChildren("+json.dumps(str(level)+'%')+")")
  dock(c)
  return (True,None)
 if getattr(r,'lex_busy',False) or getattr(r,'lex_detail_open',False):return (True,None)
 if getattr(r,'lex_quiz',None) and r.lex_quiz[0] is c:
  if k in ('pick0','pick1','pick2','pick3','answer'):quick_answer(r,c,k)
  return (True,None)
 if getattr(r,'lex_practice',None):return (True,None)
 if k=='continue' and (r.state!='answer' or not getattr(r,'lex_pending',None)):return (True,None)
 if k in ('rate1','rate2','rate3','known','continue','answer') or k.startswith('pick'):
  label={'rate3':'认识','rate2':'艰难想起','rate1':'不会','known':'已掌握','continue':'继续','answer':'不会'}.get(k)
  if k.startswith('pick'):label='选了 '+ 'ABCD'[r.lex_choices.index(int(k[-1]))]+(' · 正确' if k=='pick0' else ' · 答错')
  feedback(c,label)
 cur_step=step(c)
 if k=='continue':
  if cur_step==4 and quick_senses(c.note()['Word']) and quick_queue(c):
   r.lex_review_grade=r.lex_pending
   r.lex_review_card_id=c.id
   r._showQuestion()
  else:r._answerCard(r.lex_pending)
  return (True,None)
 if k in ('rate1','rate2','rate3'):
  if cur_step==1:
   save_local_undo(r,c)
   now=time.time()
   st=ensure_learn_state(c,now)
   st['r1_views']=st.get('r1_views',0)+1
   st['r1_last']=k
   st['last_ts']=now
   if k=='rate3':
    st['stage']=2
   else:
    st['stage']=1
    banner(recent+'　·　稍后再看',1800)
   record_turn(c.id,now)
   mw.pm.save()
   r.nextCard()
   return (True,None)
  if cur_step==2 and r.state=='answer' and getattr(r,'lex_wrong',None)==c.id:
   r.lex_wrong=None
   r.nextCard()
   return (True,None)
  if r.state=='question' and cur_step==4:
   r.lex_pending=int(k[-1]);r._showAnswer();return (True,None)
  if r.state=='question' and cur_step==3:
   if k=='rate3':
    r.state='answer'
    r._answerCard(3)
   else:
    r.lex_pending=int(k[-1])
    r._showAnswer()
   return (True,None)
  if r.state=='answer' and cur_step==4:
   grade=int(k[-1])
   if quick_senses(c.note()['Word']) and quick_queue(c):
    r.lex_review_grade=grade
    r.lex_review_card_id=c.id
    r._showQuestion()
   else:
    r._answerCard(grade)
   return (True,None)
  if r.state=='answer' and cur_step==3:
   r._answerCard(int(k[-1]))
 elif k=='known':
  prev_known=deepcopy(mw.col.get_config('floraKnownCards',[]))
  prev_master=deepcopy(mw.pm.profile.get('lexMasterDay'))
  prev_checkins=deepcopy(mw.col.get_config('floraCheckinDates',[]))
  remember(c,extra_undo={'known_cards':prev_known,'master_day':prev_master,'checkin_dates':prev_checkins})
  hday=str(mw.col.sched.today)
  memo=mw.pm.profile.get('lexMasterDay',{})
  if memo.get('day')!=hday:memo={'day':hday,'ids':[]}
  memo['ids']=list(set(memo['ids']) | {c.id})
  mw.pm.profile['lexMasterDay']=memo
  learn_states().pop(str(c.id),None)
  mw.pm.save()
  checkin(mw.col)
  known=set(mw.col.get_config('floraKnownCards',[]))
  known.add(c.id)
  mw.col.set_config('floraKnownCards',sorted(known))
  r.suspend_current_card()
  QTimer.singleShot(150,lambda:mark_answer_undo(r,c,0))
  QTimer.singleShot(500,lambda:mark_answer_undo(r,c,0))

 elif r.state=='question' and cur_step==2:
  save_local_undo(r,c)
  now=time.time()
  st=ensure_learn_state(c,now)
  st['last_ts']=now
  if k in ('pick0','pick1','pick2','pick3','answer'):
   stat=quick_record(c)['stats'].setdefault('__default__',{})
   update_weight(stat,'correct' if k=='pick0' else 'wrong',now,
                 hinted=getattr(r,'lex_hint',False) or st.get('r2_retry',False))
  if k=='pick0':
   if not st.get('r2_attempted'):
    st['r2_attempted']=True
    st['r2_first_total']=1
    st['r2_first_correct']=1
    st['r2_first_rate']=1.0
   st['stage']=3
   st['r2_done']=True
   st['r2_retry']=False
   record_turn(c.id,now)
   mw.pm.save()
   r.nextCard()
  elif k.startswith('pick') or k=='answer':
   if not st.get('r2_attempted'):
    st['r2_attempted']=True
    st['r2_first_total']=1
    st['r2_first_correct']=0
    st['r2_first_rate']=0.0
   st['r2_errors']=st.get('r2_errors',0)+1
   st['r2_retry']=True
   weak_senses=st.setdefault('r2_weak_senses',[])
   if '__default__' not in weak_senses:weak_senses.append('__default__')
   record_turn(c.id,now)
   mw.pm.save()
   r.lex_wrong=c.id
   r._showAnswer()
   banner(recent+'　·　'+tests[c.note()['Word']][0]+'　·　稍后再练',2600)
   r.lex_wrong=c.id
 return (True,None)
_original_show_answer=Reviewer._showAnswer
def show_answer(self):
 if getattr(self,'lex_detail_open',False) or getattr(self,'lex_busy',False):return
 if getattr(self,'lex_quiz',None) and self.lex_quiz[0] is self.card:
  quick_answer(self,self.card,'answer')
 elif not getattr(self,'lex_busy',False):_original_show_answer(self)
Reviewer._showAnswer=show_answer

def ensure_top_of_new_queue(r,c):
 if c.type!=0:return None
 col=mw.col
 q=col.sched.get_queued_cards(fetch_limit=64)
 top_new=next((x.card.id for x in q.cards if x.card.ctype==0),None)
 if top_new==c.id:return None
 min_due=col.db.scalar('select min(due) from cards where type=0 and queue=0 and did=?',c.did)
 if min_due is None:return None
 prev_step=col.undo_status().last_step
 if min_due>0:
  col.sched.reposition_new_cards([c.id],starting_from=min_due-1,step_size=1,randomize=False,shift_existing=False)
 else:
  col.sched.reposition_new_cards([c.id],starting_from=0,step_size=1,randomize=False,shift_existing=True)
 repo_step=col.undo_status().last_step
 col.sched.get_queued_cards(fetch_limit=64)
 started=c.timer_started
 c.load()
 c.timer_started=started
 if getattr(r,'_v3',None) is not None:
  r._v3.states.CopyFrom(col._backend.get_scheduling_states(c.id))
 return repo_step if repo_step>prev_step else None

def guard(val,r,c):
 if getattr(r,'lex_practice',None):return (False,val[1])
 if active(c):
  cur_step=step(c)
  if cur_step in (1,2):
   if cur_step==1 and val[1] in (1,2,3,4):
    mapped=min(3,int(val[1]))
    QTimer.singleShot(0,lambda:message((False,None),f'lex:{c.id}:rate{mapped}',r))
   elif cur_step==2 and r.state=='answer' and getattr(r,'lex_wrong',None)==c.id:
    QTimer.singleShot(0,lambda:message((False,None),f'lex:{c.id}:rate1',r))
   return (False,val[1])
  remember(c)
  repo_step=ensure_top_of_new_queue(r,c)
  if repo_step is not None:
   entries=undo_history(r)
   if entries and entries[-1]['cid']==c.id:
    entries[-1]['repo_step']=repo_step
  if cur_step==4 and getattr(r,'lex_review_grade',None) and getattr(r,'lex_review_card_id',None)==c.id:
   return (True,r.lex_review_grade)
  if getattr(r,'lex_pending',None):return (True,r.lex_pending)
  if getattr(r,'lex_wrong',None)==c.id:return (True,1)
  if c.type in (0,1) and val[1]==4:return (True,3)
 return val
def reset(c):mw.reviewer.lex_wrong=None;mw.reviewer.lex_pending=None
def labels(items,r,c):
 if active(c) and getattr(r,'lex_wrong',None)==c.id:return ((1,'再练一次'),)
 return items
def bottom(content,ctx):
 if isinstance(ctx,ReviewerBottomBar):
  content.head+='''<style>button[data-ease],button#ansbut{min-width:134px!important;min-height:50px!important;font:600 19px "Microsoft YaHei"!important;margin:0 9px!important;border-radius:14px!important}button[data-ease] span,.stattxt{font:16px "Microsoft YaHei"!important}td:has(button[data-ease]){padding-top:12px!important;padding-bottom:5px!important}</style>'''
def today():
 if mw.state=='review':return
 did=selected()
 if did:
  mw.col.decks.select(root_id());mw.col.startTimebox();mw.moveToState('review')
def links(ls,t):
 ls.append(t.create_link('lexundo','返回上一步',backtrack))
 ls.append(t.create_link('lexbook','生词本',book))
 ls.append(t.create_link('lexmic','语音关',mic_toggle,id='lexmic'))
 ls[0]=t.create_link('decks','首页',lambda:mw.moveToState('deckBrowser'),id='decks')
def silence(c,sounds):
 if active(c):sounds.clear()
h.reviewer_will_play_answer_sounds.append(silence)
h.top_toolbar_did_init_links.append(links)
h.webview_will_set_content.append(bottom)
h.card_will_show.append(render)
h.webview_did_receive_js_message.append(message)
h.reviewer_will_answer_card.append(guard)
h.reviewer_will_init_answer_buttons.append(labels)
from aqt.qt import QDialog,QFormLayout,QComboBox,QSpinBox,QDialogButtonBox,QTimer
from aqt.deckbrowser import DeckBrowser
def selected():
 did=mw.col.get_config('floraBook',0)
 if did and mw.col.decks.get(did,default=False):return did
 return mw.col.decks.id_for_name('英语 · 概念与语境')
def root_id():
 return mw.col.decks.id_for_name('每日学习') or selected()
def books():
 return [x for x in mw.col.decks.all_names_and_ids() if x.name.startswith('每日学习::') and not mw.col.decks.get(x.id)['dyn']]
def choose_book(col,did,limit):
 root=col.decks.id_for_name('每日学习')
 assert root and any(x.id==did for x in books())
 for x in books():
  deck=col.decks.get(x.id)
  deck['newLimit']=None if x.id==did else 0
  deck['reviewLimit']=9999
  col.decks.update_dict(deck)
 conf=col.decks.config_dict_for_deck_id(root)
 conf['new']['perDay']=limit
 conf['rev']['perDay']=9999
 conf['newMix']=0
 col.decks.update_config(conf)
 current=col.decks.get(did);current['newLimit']=limit;col.decks.update_dict(current)
 col.set_config('floraBook',did);col.decks.select(root)
def settings():
 from aqt.qt import QLabel,QProgressBar
 d=QDialog(mw);d.setWindowTitle('词书与学习设置');d.setMinimumWidth(490)
 d.setStyleSheet('QDialog{font:16px "Microsoft YaHei"} QComboBox,QSpinBox,QPushButton{padding:8px;font-size:16px}')
 f=QFormLayout(d);f.setContentsMargins(28,30,28,30);f.setSpacing(20)
 b=QComboBox();limit=QSpinBox();limit.setRange(0,9999)
 counts=book_counts(mw.col)
 for x in books():
  b.addItem(f"{x.name.split('::',1)[1]}　·　共 {counts[x.id][0]:,} 词",x.id)
 if not b.count():return
 b.setCurrentIndex(max(0,b.findData(selected())))
 limit.setValue(mw.col.decks.config_dict_for_deck_id(root_id())['new']['perDay'])
 info=QLabel();info.setStyleSheet('font: 15px "Microsoft YaHei UI"')
 bar=QProgressBar();bar.setTextVisible(False);bar.setFixedHeight(10)
 bar.setStyleSheet('QProgressBar{border:none;border-radius:5px;background:#dcebe9} QProgressBar::chunk{background:#21877f;border-radius:5px}')
 def refresh(*args):
  total,done=counts[b.currentData()]
  info.setText(f'已学 {done:,} 词　　剩余 {total-done:,} 词')
  bar.setRange(0,max(total,1));bar.setValue(done)
 b.currentIndexChanged.connect(refresh);refresh()
 f.setVerticalSpacing(14)
 f.addRow('当前词书',b);f.addRow('学习进度',info);f.addRow('',bar);f.addRow('每日新学上限',limit)
 box=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
 box.accepted.connect(d.accept);box.rejected.connect(d.reject);f.addRow(box)
 if d.exec():
  choose_book(mw.col,b.currentData(),limit.value());mw.reset()
def mastery_today(col):
 memo=mw.pm.profile.get('lexMasterDay',{})
 if memo.get('day')!=str(col.sched.today):return set()
 ids=','.join(str(int(cid)) for cid in set(memo.get('ids',[])))
 if not ids:return set()
 return set(col.db.list(f'select id from cards where queue=-1 and id in ({ids})'))

def replacement_count(col,did,available):
 # Only a graded new card has spent a scheduler slot. An immediate skip costs nothing.
 marked=mastery_today(col)
 if not marked:return 0
 start=max((col.sched.day_cutoff-86400)*1000,col.get_config('floraPlanStart',0))
 seen=set(col.db.list("""select distinct cid from revlog where id>=? and ease>0
                         and type=0 and lastIvl=0""",start))
 spent=len(seen & marked)
 if not spent:return 0
 decks=','.join(str(d.id) for d in col.decks.all_names_and_ids() if d.name.startswith('每日学习::'))
 if not decks:return 0
 active_count=col.db.scalar(f"""select count(*) from cards where did in ({decks}) and queue>=0
    and id in (select cid from revlog where id>=? and ease>0 and type=0 and lastIvl=0)""",start)
 limit=col.decks.config_dict_for_deck_id(root_id())['new']['perDay']
 stock=col.db.scalar('select count(*) from cards where did=? and queue=0 and type=0',did)
 return max(0,min(spent,limit-active_count-available,stock-available))

def day_counts(did,n):
 col=mw.col
 start=max((col.sched.day_cutoff-86400)*1000,col.get_config('floraPlanStart',0))
 new=rev=dn=dr=0
 ids=','.join(str(x.id) for x in books()) or str(did)
 rows=col.db.all(f'''select c.id,c.type,c.queue,c.due,min(case when r.ease>0 and r.type=0 and r.lastIvl=0 then r.id end),max(case when r.ease>0 then r.id end)
 from cards c left join revlog r on c.id=r.cid where c.did in ({ids}) group by c.id''')
 for cid,typ,q,due,first,last in rows:
  if q<0:continue
  done=bool(last and last>=start)
  pending=q in (1,3,2) and due<(col.sched.day_cutoff if q==1 else col.sched.today+1)
  if not (done or pending):continue
  fresh=(first is not None and first>=start) or (first is None and typ==0)
  if fresh:new+=1;dn+=int(not pending)
  else:rev+=1;dr+=int(not pending)
 return new+n.new_count+replacement_count(col,did,n.new_count),rev,dn,dr
def study_date(col):
 from datetime import datetime
 return datetime.fromtimestamp(col.sched.day_cutoff-86400).date().isoformat()

def checkin_days(col):
 from datetime import datetime,timedelta
 boundary=datetime.fromtimestamp(col.sched.day_cutoff-86400)
 offset=timedelta(hours=boundary.hour,minutes=boundary.minute)
 days=set(col.get_config('floraCheckinDates',[]))
 ids=','.join(str(x.id) for x in books())
 if ids:
  for stamp in col.db.list(f"""select distinct r.id from revlog r join cards c on c.id=r.cid
      where c.did in ({ids}) and r.ease>0"""):
   days.add((datetime.fromtimestamp(stamp/1000)-offset).date().isoformat())
 return days

def checkin(col):
 days=checkin_days(col)
 day=study_date(col)
 if day not in days:
  days.add(day)
  col.set_config('floraCheckinDates',sorted(days))

def record_checkin(reviewer,card,ease):
 if active(card) and ease>0:checkin(mw.col)

h.reviewer_did_answer_card.append(record_checkin)

def book_counts(col):
 groups={x.id:set() for x in books()}
 learned=set()
 known=set(col.get_config('floraKnownCards',[]))
 for deck,fields,typ,q,cid,seen in col.db.all("""select c.did,n.flds,c.type,c.queue,c.id,
 exists(select 1 from revlog r where r.cid=c.id and r.ease>0)
 from cards c join notes n on n.id=c.nid"""):
  if deck not in groups:continue
  word=fields.split('\x1f',1)[0].strip().casefold()
  if not word:continue
  groups[deck].add(word)
  if typ>0 or seen or (q==-1 and cid in known):learned.add(word)
 return {k:(len(v),len(v & learned)) for k,v in groups.items()}

def home_progress(col,did):
 ids=','.join(str(x.id) for x in books())
 if not ids:return 0,0,0,0,0
 # Word is the first field of the Lexicon note type. Count duplicate words once.
 known=set(col.get_config('floraKnownCards',[]))
 rows=col.db.all(f"""select n.flds,c.did,c.type,c.queue,c.id,
 exists(select 1 from revlog r where r.cid=c.id and r.ease>0)
 from cards c join notes n on n.id=c.nid where c.did in ({ids})""")
 all_words=set();learned=set();remaining=set();book_new=set()
 for fields,deck,typ,queue,cid,answered in rows:
  word=fields.split('\x1f',1)[0].strip().casefold()
  if not word:continue
  all_words.add(word)
  if typ>0 or answered or (cid in known and queue==-1):learned.add(word)
  elif deck==did and queue>=0:book_new.add(word)
 # A word suspended before studying is still part of the collection.
 remaining=all_words-learned
 return len(book_new-learned),len(checkin_days(col)),len(learned),len(remaining),len(all_words)

def home(db,content):
 did=selected()
 if not did:return
 memo=mw.pm.profile.get('lexMasterDay',{})
 known=set(mw.col.get_config('floraKnownCards',[]))
 if memo.get('day')==str(mw.col.sched.today) and memo.get('ids'):
  imported=known | set(memo['ids'])
  if imported!=known:mw.col.set_config('floraKnownCards',sorted(imported))
 def walk(n):
  if n.deck_id==root_id():return n
  for child in n.children:
   found=walk(child)
   if found:return found
 n=walk(db._render_data.tree)
 if n is None:return
 title=escape(mw.col.decks.get(did)['name'].split('::')[-1])
 new,rev,dn,dr=day_counts(did,n)
 book_left,checkins,learned,left,total=home_progress(mw.col,did)
 content.tree=''
 planned=new+rev
 done=dn+dr
 pending=max(0,planned-done)
 pct=100*done/planned if planned else 0
 overall=100*learned/total if total else 0
 signed=study_date(mw.col) in checkin_days(mw.col)
 caption='今日还剩' if pending else ('今日已完成' if planned else '今日暂无任务')
 number=f'{pending}<small> 词</small>' if pending else ('100<small>%</small>' if planned else '0')
 content.stats="""<style>
center>table{display:none!important}
#home{--ink:#173746;--muted:#55717d;--accent:#13776f;--track:#e0edeb;--paper:#ffffffdf;--gold:#ac6422;width:min(820px,90vw);margin:clamp(16px,calc(36vh - 200px),240px) auto 36px;text-align:left;color:var(--ink);font:16px/1.5 "Segoe UI","Microsoft YaHei UI",sans-serif;font-variant-numeric:tabular-nums}
.nightMode #home{--ink:#eff8fa;--muted:#b5cbd5;--accent:#71d9c8;--track:#39545e;--paper:#233743f2;--gold:#ffc783}
#home *{box-sizing:border-box}
#home .summary,#home .line,#home .head,#home .main,#home .stamp,#home button{display:flex;align-items:center;justify-content:space-between;gap:14px}
#home .summary{padding:0 12px;margin-bottom:36px;gap:42px;color:var(--muted)}
#home .stamp{color:var(--gold);white-space:nowrap;gap:10px}
#home .stamp svg{width:38px;height:38px}
#home strong{color:var(--ink);font-size:20px;font-weight:600}
#home .stamp strong{color:inherit;font-size:24px}
#home .bar{height:8px;border-radius:10px;background:var(--track);overflow:hidden;margin-top:10px}
#home .bar i{display:block;height:100%;background:linear-gradient(90deg,#21877f,#52b9a6);border-radius:inherit}
#home .panel{padding:34px 44px 38px;background:var(--paper);border:1px solid #91b4b835;border-radius:30px;box-shadow:0 18px 60px #234e5c0e}
#home h1{font:600 28px/1.4 "Microsoft YaHei UI";margin:0;color:inherit;overflow-wrap:anywhere}
#home button{font:inherit;background:none;border:0;box-shadow:none;text-shadow:none;margin:0;padding:8px 0;color:var(--muted);cursor:pointer;gap:8px;white-space:nowrap}
#home #opts:hover{color:var(--accent)}
#home .main{gap:9%;margin:34px 0}
#home .ring{position:relative;width:32%;aspect-ratio:1;display:grid;place-content:center;text-align:center;color:var(--accent)}
#home .ring svg{position:absolute;inset:0;width:100%;height:100%;transform:rotate(-90deg)}
#home .num{font:600 clamp(42px,5vw,66px)/1.2 "Segoe UI";letter-spacing:-2px}
#home .num small{font-size:.48em;letter-spacing:0}
#home .caption{font-size:18px;font-weight:600}
#home .detail{flex:1;color:var(--muted)}
#home .line em{font-style:normal;font-weight:600;font-size:26px;color:var(--accent)}
#home .sub{margin-top:5px;font-size:15px;color:var(--muted)}
#home .row+.row{border-top:1px solid var(--track);padding-top:16px;margin-top:16px}
#home #start{background:#176d70;color:white;width:100%;justify-content:center;border-radius:16px;padding:16px;font-size:20px;font-weight:600;gap:18px}
#home #start:hover{background:#12595e}
#home .foot{text-align:center;color:var(--muted);margin-top:18px;font-size:15px}
@media(max-width:680px){#home .panel{padding:22px}#home .summary{flex-direction:column;align-items:stretch;gap:14px;margin-bottom:20px}#home .stamp{justify-content:center}#home .main{flex-direction:column;gap:18px;margin:20px 0}#home .ring{width:160px}#home .detail{width:100%}#home h1{font-size:21px}#home .line{gap:5px;font-size:14px}#home #opts{font-size:14px}}
</style>"""+f"""
 {landscape}
 <div id="home">
 <div class="summary">
 <div class="stamp" title="{'今日已签到' if signed else '学习第一个单词后自动签到'}">
 <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="6" width="24" height="23" rx="5"/><path d="M10 3v6m12-6v6M4 13h24"/><path d="M11 21l3 3 7-7" opacity="{int(signed)}"/></svg>
 <span>累计签到 <strong>{checkins}</strong> 天</span></div>
 <div style="flex:1"><div class="line"><span>全部词书　已学 <strong>{learned}</strong> / {total} 词</span><span>剩余 <strong>{left}</strong> 词</span></div>
 <div class="bar" title="{overall:.1f}%"><i style="width:{overall}%"></i></div></div></div>
 <div class="panel"><div class="head"><h1>{title}</h1>
 <button id="opts" onclick="pycmd('floraBook')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M3 7h4m5 0h9M3 17h9m5 0h4"/><circle cx="9.5" cy="7" r="2.5"/><circle cx="14.5" cy="17" r="2.5"/></svg>词书与学习设置</button></div>
 <div class="main"><div class="ring">
 <svg viewBox="0 0 200 200" fill="none" stroke-width="11"><defs><linearGradient id="floraTeal" x2="1" y2="1"><stop stop-color="#156977"/><stop offset="1" stop-color="#60c9ae"/></linearGradient></defs>
 <circle cx="100" cy="100" r="92" stroke="var(--track)"/><circle cx="100" cy="100" r="92" pathLength="100" stroke="url(#floraTeal)" stroke-linecap="round" stroke-dasharray="{pct} 100" opacity="{int(done>0)}"/></svg>
 <div class="caption">{caption}</div><div class="num">{number}</div><div class="sub">已完成 {done} / {planned} 词</div></div>
 <div class="detail"><div class="row"><div class="line"><strong>今日待新学</strong><span><em>{max(0,new-dn)}</em> 词</span></div>
 <div class="line sub"><span>本词书剩余 {book_left} 词</span><span>已完成 {dn} / {new}</span></div></div>
 <div class="row"><div class="line"><strong>今日待复习</strong><span><em>{max(0,rev-dr)}</em> 词</span></div>
 <div class="line sub"><span>全部词书</span><span>已完成 {dr} / {rev}</span></div></div></div></div>
 <button id="start" onclick="pycmd('floraStart')">{'继续学习' if done else '开始今天的学习'} <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h16m-7-7 7 7-7 7"/></svg></button>
 </div><div class="foot">今日另标记已掌握 {len(mastery_today(mw.col))} 词　·　不计入今日任务</div></div>"""
def homecmd(handled,msg,ctx):
 if isinstance(ctx,DeckBrowser) and msg in ('floraStart','floraBook'):
  QTimer.singleShot(0,today if msg=='floraStart' else settings);return (True,None)
 return handled
def tidy(db):
 if selected():QTimer.singleShot(350,lambda:mw.bottomWeb.hide() if mw.state=='deckBrowser' else None)
def reveal(new,old):
 if old in ('review','deckBrowser') and new!='review':mw.bottomWeb.show()
h.state_did_change.append(reveal)
h.deck_browser_will_render_content.append(home)
h.deck_browser_did_render.append(tidy)
h.webview_did_receive_js_message.append(homecmd)

from aqt.deckbrowser import DeckBrowserBottomBar
from aqt.toolbar import TopToolbar
def polish(content,ctx):
 if isinstance(ctx,Reviewer):content.head+=reviewer_styles
 if isinstance(ctx,DeckBrowserBottomBar):content.head+='<style>body{display:none!important}</style>'
 elif isinstance(ctx,TopToolbar):content.head+='<style>#add,#sync,#study{display:none!important}a.hitem{font:15px "Microsoft YaHei UI"!important;color:#365567!important}</style>'
 elif isinstance(ctx,ReviewerBottomBar):content.head+='<style>button[data-ease] span{position:static!important;display:block!important;line-height:24px!important;transform:none!important;margin:0!important}button#ansbut .stattxt{display:none!important}button[data-ease],button#ansbut{padding:8px 14px!important;height:auto!important;box-shadow:none!important;border:1px solid #ded6da!important}button[data-ease="3"]{background:#216977!important;color:white!important}button[data-ease="3"] span{color:#fff!important}button[data-ease]:hover{border-color:#b87d90!important}td:has(button[data-ease]){padding:2px!important}</style>'
h.webview_will_set_content.append(polish)


def finish(new,old):
 if new=='overview' and old=='review':
  QTimer.singleShot(320,lambda:mw.moveToState('deckBrowser') if mw.state=='overview' and mw.col.sched.counts()==(0,0,0) else None)
h.state_did_change.append(finish)
import json
def dock(c):
 r=mw.reviewer
 if mw.state!='review' or not r.card or c.id!=r.card.id:return
 is_active=bool(active(c))
 want_bottom=not is_active
 if mw.bottomWeb.isVisible()!=want_bottom:mw.bottomWeb.setVisible(want_bottom)
 if is_active:
  if abs(mw.web.zoomFactor()-scale()/100)>.001:mw.web.setZoomFactor(scale()/100)
 else:
  mw.web.eval("delete document.documentElement.dataset.lexScene")
def delayed(c):
 dock(c)
 QTimer.singleShot(120,lambda:dock(c) if mw.state=='review' else None)
h.reviewer_did_show_question.append(delayed)
h.reviewer_did_show_answer.append(delayed)

def scale():return int(mw.pm.profile.get('lexScale',100))
# Paint the scenery on the document. It cannot sit over the controls.
from base64 import b64encode
def scenic_svg(source):
 raw='<svg xmlns="http://www.w3.org/2000/svg"'+source+'</svg>'
 return 'url("data:image/svg+xml;base64,'+b64encode(raw.encode()).decode()+'")'
_ridge=scenic_svg(' viewBox="0 330 1600 570" preserveAspectRatio="none">\n<defs><linearGradient id="ridgeWash" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#c2d8df"/><stop offset="0.54" stop-color="#e1edf1"/><stop offset="1" stop-color="#f8fafb" stop-opacity="0"/></linearGradient><linearGradient id="fog"><stop stop-color="#fafbfc" stop-opacity="0"/><stop offset=".14" stop-color="#fafbfc" stop-opacity=".07"/><stop offset=".34" stop-color="#fafbfc" stop-opacity=".85"/><stop offset=".66" stop-color="#fafbfc" stop-opacity=".85"/><stop offset=".86" stop-color="#fafbfc" stop-opacity=".07"/><stop offset="1" stop-color="#fafbfc" stop-opacity="0"/></linearGradient></defs>\n<path fill="url(#ridgeWash)" d="M0 750 C64 759 91 741 164 740 S263 725 318 707 S409 697 510 661 C588 634 635 646 712 616 S836 585 892 582 S1019 557 1086 535 C1152 520 1190 485 1244 468 S1322 424 1380 411 S1454 377 1510 366 Q1555 360 1600 332 V900H0Z"/><rect x="0" y="330" width="1600" height="570" fill="url(#fog)"/>\n')
_birds=scenic_svg(' viewBox="0 0 140 66" fill="none" stroke="#77929f" stroke-width="2" stroke-linecap="round"><path d="M70 15q10-1 17 7 5-11 17-12M22 35q8 0 12 6 5-8 12-8M91 49q5 0 9 5 3-6 10-7"/>')
_sun=scenic_svg(''' viewBox="-230 -230 560 560">
<defs>
 <radialGradient id="glow"><stop stop-color="#ffdbad" stop-opacity=".38"/><stop offset="1" stop-color="#ffdbad" stop-opacity="0"/></radialGradient>
 <linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ffb578"/><stop offset="1" stop-color="#ffdfab"/></linearGradient>
</defs>
<circle cx="50" cy="50" r="280" fill="url(#glow)"/><circle cx="50" cy="50" r="50" fill="url(#s)"/>''')
landscape="""<style>
body{
 --sunX:83vw;--birdX:76vw;--sunD:min(28vw,56vh);
 --shade:none;--sky:#fafbfc;
 background-color:var(--sky)!important;
 background-image:var(--shade),"""+_birds+','+_sun+','+_ridge+"""!important;
 background-size:100% 100%,4vw auto,var(--sunD) var(--sunD),100% 63.334%!important;
 background-position:0 0,var(--birdX) 30vh,calc(var(--sunX) - var(--sunD)/2) calc(33vh - var(--sunD)/2),left bottom!important;
 background-attachment:fixed!important;background-repeat:no-repeat!important;
}
body.nightMode,.nightMode body{--shade:linear-gradient(#101822ca,#101822ca);--sky:#1c2832}
@media(max-width:1500px){body{--sunX:89vw;--birdX:81vw}}
</style>"""
reviewer_landscape="""<style>
#lexBg{
 display:none;position:fixed;inset:0;z-index:-1;pointer-events:none;contain:strict;transform:translateZ(0);
 --sunX:83vw;--birdX:76vw;--sunD:min(28vw,56vh);
 --shade:none;
 background-color:transparent;
 background-image:var(--shade),"""+_birds+','+_sun+','+_ridge+""";
 background-size:100% 100%,4vw auto,var(--sunD) var(--sunD),100% 63.334%;
 background-position:0 0,var(--birdX) 30vh,calc(var(--sunX) - var(--sunD)/2) calc(33vh - var(--sunD)/2),left bottom;
 background-repeat:no-repeat;
}
html[data-lex-scene="1"] #lexBg{display:block}
html[data-lex-scene="1"] body{background-color:#fafbfc!important;background-image:none!important}
html[data-lex-scene="1"] body.nightMode,html[data-lex-scene="1"] .nightMode body{background-color:#1c2832!important}
html[data-lex-scene="1"] body.nightMode #lexBg,html[data-lex-scene="1"] .nightMode #lexBg{--shade:linear-gradient(#101822ca,#101822ca)}
@media(max-width:1500px){#lexBg{--sunX:89vw;--birdX:81vw}}
</style>"""
theme="""<style>
html[data-lex-scene="1"] body.card:not(.nightMode){color:#203244}
html[data-lex-scene="1"] body.card main{max-width:880px;margin:30px auto 55px;font-size:18px;--rose:#234457;--muted:#506578;--line:#dce5ea;--blue:#215fc0;--green:#116e65;--tint:#e9f6f2;will-change:transform;transform:translateZ(0);contain:layout style}
html[data-lex-scene="1"] body.card.nightMode main{--rose:#dce7ef;--muted:#bccee1;--line:#435567;--blue:#94bcff;--green:#83e2ca;--tint:#20382f}
html[data-lex-scene="1"] body.card main section,html[data-lex-scene="1"] body.card main article,html[data-lex-scene="1"] body.card .nuanceCard,html[data-lex-scene="1"] body.card .memoryDiagram,html[data-lex-scene="1"] body.card .synCard{contain:layout style paint}
main header{border:0;padding:6px 0 0}header label{display:none}header .ridge{float:right;width:26%;height:auto;margin-top:6px}
main h1{font-size:46px;margin:0 0 9px}main .stage{color:var(--muted);font-size:16px}
main aside{margin:14px 0 18px;font-size:17px;line-height:1.7;float:none;text-align:left}
.facts{display:flex;align-items:center;flex-wrap:wrap;gap:8px 28px}
.facts span{white-space:nowrap}.facts strong{margin-left:9px}.facts .score{color:var(--blue)}
.where{margin-top:6px}.where span{color:var(--rose);margin-left:12px}
main .coreChinese{font-size:26px;line-height:1.45;font-weight:700;color:#ba3841;margin:6px 0 8px}
.nightMode main .coreChinese{color:#ff9ca1}
main .coreEnglish{font:normal 21px/1.48 Georgia,serif;color:var(--rose);display:block;margin:2px 0 0}
main .coreNote{margin:10px 0 0;padding-top:9px;border-top:1px dashed #c7e0d6;font-size:15.5px;line-height:1.6;color:var(--muted)}
.nightMode main .coreNote{border-top-color:#355649}
.nuanceCard{margin:14px 0 18px;padding:15px 20px;background:var(--paper);border:1px solid var(--line);border-radius:15px}
.nuanceHead{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;font-weight:700;font-size:16.5px;color:var(--rose)}
.nuanceHead small{font-size:13px;font-weight:500;color:var(--muted)}
.nuanceRows{display:flex;flex-direction:column;gap:10px}
.nuanceRow{display:grid;grid-template-columns:56px minmax(0,1fr);gap:10px 14px;align-items:center}
.nuanceKey{font-size:14.5px;font-weight:650;color:var(--muted);white-space:nowrap}
.nuanceVal{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;min-width:0}
.scaleTrack{display:inline-grid;grid-template-columns:repeat(5,minmax(46px,1fr));gap:4px;background:#eef3f6;padding:3px;border-radius:9px}
.nightMode .scaleTrack{background:#212c36}
.scaleStep{text-align:center;font-size:12.5px;line-height:1.4;padding:3px 6px;border-radius:6px;color:#788c9c;white-space:nowrap}
.nightMode .scaleStep{color:#8da1b2}
.scaleStep.onTone1,.scaleStep.onTone2{background:#fbe6e8;color:#b22f3a;font-weight:700}
.scaleStep.onTone3{background:#e1eef3;color:#1f5266;font-weight:700}
.scaleStep.onTone4,.scaleStep.onTone5{background:#ddf3ec;color:#0e6c5c;font-weight:700}
.nightMode .scaleStep.onTone1,.nightMode .scaleStep.onTone2{background:#4d252b;color:#ff9ea5}
.nightMode .scaleStep.onTone3{background:#26404d;color:#a8dce8}
.nightMode .scaleStep.onTone4,.nightMode .scaleStep.onTone5{background:#1b463d;color:#88e5cd}
.scaleStep.onForm{background:#ddeaf8;color:#1b4f96;font-weight:700}
.nightMode .scaleStep.onForm{background:#243c59;color:#9cc4ff}
.nuanceNote{font-size:14.5px;color:var(--muted);line-height:1.45}
.sceneTags{display:flex;flex-wrap:wrap;gap:7px}
.sceneTag{display:inline-block;padding:3px 11px;border-radius:999px;background:#edf5f8;border:1px solid #d5e4eb;color:#265266;font-size:14px;font-weight:500}
.nightMode .sceneTag{background:#243542;border-color:#3a5060;color:#c3dce8}
.memoryDiagram{margin:16px 0 22px;padding:15px 18px;background:#fffaf1;border:1px solid #eee1ca;border-radius:16px;color:#74552e}
.nightMode .memoryDiagram{background:#2b2721;border-color:#4b4133;color:#e3cfad}
.memoryDiagram header{display:flex;justify-content:space-between;align-items:center;margin:0 0 12px!important;padding:0!important;font-weight:700;font-size:17px;color:#876125}
.nightMode .memoryDiagram header{color:#f0cc8b}
.memoryDiagram header small{font-size:12.5px;font-weight:500;color:#9b8668}
.nightMode .memoryDiagram header small{color:#bfa886}
.memoryBody{display:flex;gap:14px;align-items:stretch;flex-wrap:wrap}
.memoryFlow{flex:1 1 380px;display:flex;gap:10px;align-items:stretch;flex-wrap:wrap;min-width:0}
.memoryFlow.stacked{flex-direction:column;gap:9px}
.memoryPartsRow{display:flex;gap:8px;align-items:stretch;flex-wrap:nowrap;min-width:0}
.memoryPiece,.memoryResult{min-width:0;display:flex;flex-direction:column;justify-content:center;gap:5px;padding:10px 14px;border-radius:10px;overflow-wrap:anywhere}
.memoryPiece{flex:1 1 96px;background:#fff;border:1px solid #eadcc3;text-align:center}
.nightMode .memoryPiece{background:#342f28;border-color:#574b3a}
.memoryPiece strong{font:700 21px Georgia,serif;color:#76531d}
.nightMode .memoryPiece strong{color:#f3d296}
.memoryPiece small{font-size:14px;line-height:1.38;color:#74552e}
.nightMode .memoryPiece small{color:#dec9a5}
.memoryPlus,.memoryArrow{align-self:center;color:#b29563;font-size:20px;font-weight:700;flex:0 0 auto}
.memoryResult{flex:2 1 160px;background:#f1e3c9}
.memoryFlow.stacked .memoryResult{flex:0 0 auto;flex-direction:row;align-items:center;justify-content:flex-start;gap:10px;padding:9px 14px}
.memoryFlow.stacked .memoryResult small{white-space:nowrap}
.nightMode .memoryResult{background:#3f3628}
.memoryResult small{font-size:12px;color:#896c3e}
.nightMode .memoryResult small{color:#ccb286}
.memoryResult strong{font-size:18px;line-height:1.4;color:#604519}
.nightMode .memoryResult strong{color:#fae2b8}
.lexSketchBox{flex:0 0 198px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;padding:8px 10px;background:#fff;border:1px solid #e8dac2;border-radius:12px}
.nightMode .lexSketchBox{background:#232a32;border-color:#445261}
.lexSketchSvg{width:176px;height:94px;display:block}
.lexSketchCap{font-size:12.5px;color:#7a6444;text-align:center;line-height:1.35}
.nightMode .lexSketchCap{color:#c9b89c}
.sk-base{stroke:#8ea3b0;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.sk-dash{stroke:#9ab0bd;fill:none;stroke-width:1.5;stroke-dasharray:4 3.5;stroke-linecap:round}
.sk-acc{stroke:#1b6978;fill:none;stroke-width:2.1;stroke-linecap:round;stroke-linejoin:round}
.sk-warm{stroke:#ba424b;fill:none;stroke-width:2.1;stroke-linecap:round;stroke-linejoin:round}
.sk-soft{fill:#d6efe9;stroke:#1b6978;stroke-width:1.8;stroke-linejoin:round}
.sk-dot{fill:#1b6978;stroke:none}
.sk-warm-dot{fill:#ba424b;stroke:none}
.sk-muted-fill{fill:#e7eff3;stroke:#8ea3b0;stroke-width:1.4;stroke-linejoin:round}
.sk-lbl{font:600 10.5px "Segoe UI","Microsoft YaHei UI",sans-serif;fill:#52687a;text-anchor:middle}
.nightMode .sk-base{stroke:#7f94a6}.nightMode .sk-dash{stroke:#7c92a4}
.nightMode .sk-acc{stroke:#78d8c8}.nightMode .sk-warm{stroke:#ff959c}
.nightMode .sk-soft{fill:#1f4440;stroke:#78d8c8}.nightMode .sk-dot{fill:#78d8c8}
.nightMode .sk-warm-dot{fill:#ff959c}.nightMode .sk-muted-fill{fill:#2d3c49;stroke:#7f94a6}
.nightMode .sk-lbl{fill:#b4c6d6}
.senseMeter{display:inline-flex;align-items:center;gap:8px;font-size:14px;color:#176b66;white-space:nowrap;margin-left:auto}
.senseMeter i{display:inline-block;width:54px;height:5px;border-radius:4px;background:linear-gradient(to right,currentColor var(--fill),#859ea433 var(--fill))}
.senseMeter em{color:#a24824;font:inherit}
.senseLine{display:flex;align-items:center;flex-wrap:wrap;gap:5px}
.nightMode .senseMeter{color:#89ded2}.nightMode .senseMeter em{color:#ffc494}
.lexHeadRow{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin:24px 0 10px}
.lexHeadRow h2{margin:0!important}
.exLegend{font-size:13px;color:var(--muted);display:flex;align-items:center;gap:10px}
.exLegend .lgT{color:#1b5ec4;font-weight:700}.exLegend .lgC{color:#c23240;font-weight:650}
.nightMode .exLegend .lgT{color:#84b6ff}.nightMode .exLegend .lgC{color:#ff8e96}
main blockquote.lexExample{margin:12px 0 2px;padding:4px 0 4px 16px;border-left:3px solid #9dc3dc;font-size:20px;line-height:1.58}
.exLine{margin:0;color:#111}
.exTarget{color:#1b5ec4;font-weight:700}
.exColloc{color:#c23240;font-weight:650}
.exAux{color:#111}
.nightMode .exLine,.nightMode .exAux{color:#f3f6fa}
.nightMode .exTarget{color:#84b6ff}
.nightMode .exColloc{color:#ff8e96}
.exTrans{margin-top:6px;color:#111;font-size:20px;font-weight:400;line-height:1.6;user-select:text}
.nightMode .exTrans{color:#f3f6fa}
.exZhTarget{color:#1b5ec4;font-weight:700}
.nightMode .exZhTarget{color:#84b6ff}

.synGrid{display:flex;flex-direction:column;gap:10px;margin:10px 0 14px}
.synCard{background:var(--paper);border:1px solid var(--line);border-radius:13px;padding:13px 18px}
.synTop{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 12px;margin-bottom:4px}
.synWord{font:700 19px Georgia,serif;color:var(--blue)}
.synZh{font-size:15px;font-weight:600;color:#ba3841}
.nightMode .synZh{color:#ff9ca1}
.synDiff{margin:0;font-size:15.5px;line-height:1.55;color:var(--rose)}
#lexZoom{position:fixed;top:12px;right:18px;display:flex;align-items:center;gap:3px;padding:4px;background:#fffefa;border:1px solid #d5e1e6;border-radius:12px;z-index:10001;box-shadow:0 2px 8px #23445814;font:600 14px "Microsoft YaHei UI";color:#34586b;will-change:transform;transform:translateZ(0);contain:layout style}
#lexZoom button{margin:0!important;padding:5px 10px!important;min-width:28px;border:0;background:#edf5f7;color:#245466;border-radius:8px;cursor:pointer;font-size:17px}
#lexZoom output{min-width:50px;text-align:center}
main section{border:0;padding:18px 23px 18px 27px}main section label,main article small{font-size:16px}
main h2{font-size:21px;margin:24px 0 10px}main article{padding:18px 23px;margin:12px 0;border:1px solid var(--line)}
main blockquote{border-left:3px solid #a1c7df;font-size:20px}main footer{font-size:17px;margin-top:4px}
main nav.grid{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;margin:20px 0}main nav.grid>button{margin:0!important;width:100%;box-sizing:border-box;height:auto;min-height:56px;padding:13px 22px;text-align:left;white-space:normal}main nav.grid+nav button{margin:0}body.card main nav button.go,body.card main nav button.go:hover{background:var(--tint);color:var(--green);border-color:#8cc8bf}main button:hover{border-color:#80b9c0}
@media(max-width:680px){header .ridge{display:none}.nuanceRow{grid-template-columns:1fr;gap:5px}.lexSketchBox{flex:1 1 100%}}
</style>"""
def memory_diagram(hint, item=None):
 if item and item.get('breakdown'):
  bd=item['breakdown']
  blocks=['<div class="memoryPiece"><strong>'+escape(p['part'])+'</strong><small>'+escape(p['meaning'])+'</small></div>' for p in bd['parts']]
  tiles='<span class="memoryPlus">+</span>'.join(blocks)
  kind=bd.get('kind','构词联想')
  image=bd.get('image','')
  sketch=item.get('sketch')
  title='拆词图示 · 极简线图' if sketch else '拆词图示'
  sketch_html=''
  if sketch and sketch.get('svg'):
   sketch_html='<div class="lexSketchBox">'+sketch['svg']+'<div class="lexSketchCap">'+escape(sketch.get('caption',''))+'</div></div>'
  if sketch:
   flow_html='<div class="memoryFlow stacked"><div class="memoryPartsRow">'+tiles+'</div><div class="memoryResult"><small>→ 记住画面</small><strong>'+escape(image)+'</strong></div></div>'
  else:
   flow_html='<div class="memoryFlow">'+tiles+'<span class="memoryArrow">→</span><div class="memoryResult"><small>记住这个画面</small><strong>'+escape(image)+'</strong></div></div>'
  return '<div class="memoryDiagram"><header><span>'+title+'</span><small>'+escape(kind)+'</small></header><div class="memoryBody">'+flow_html+sketch_html+'</div></div>'
 if not hint:
  return ''
 source, separator, result = hint.partition('→')
 if not separator:
  result=source
  source=''
 parts=[part.strip() for part in source.split('+') if part.strip()]
 blocks=[]
 for part in parts:
  match=_RE_PART_PAREN.fullmatch(part)
  if match:
   head,meaning=match.groups()
  else:
   mixed=_RE_PART_LATIN.search(part)
   head=mixed.group().strip() if mixed else '联想'
   meaning=part
   if mixed and '联想成' in part:
    meaning=part.split('联想成',1)[1].strip()
  blocks.append('<div class="memoryPiece"><strong>'+escape(head)+'</strong><small>'+escape(meaning)+'</small></div>')
 tiles='<span class="memoryPlus">+</span>'.join(blocks)
 return '<div class="memoryDiagram"><header><span>拆词图示</span><small>联想记忆</small></header><div class="memoryBody"><div class="memoryFlow">'+tiles+'<span class="memoryArrow">→</span><div class="memoryResult"><small>记住这个画面</small><strong>'+escape(result.strip().rstrip('。'))+'</strong></div></div></div></div>'
def nuance_panel(item):
 if not item:return ''
 t=item['tone'];f=item['formality'];scenes=item.get('scenes',[])
 tone_labels=('贬义','偏负','中性','偏正','褒义')
 form_labels=('口语','日常','通用','偏正式','正式学术')
 t_steps=''.join(f'<span class="scaleStep{" onTone"+str(i) if i==t["level"] else ""}">{lbl}</span>' for i,lbl in enumerate(tone_labels,1))
 f_steps=''.join(f'<span class="scaleStep{" onForm" if i==f["level"] else ""}">{lbl}</span>' for i,lbl in enumerate(form_labels,1))
 chips=''.join(f'<span class="sceneTag">{escape(sc)}</span>' for sc in scenes)
 return (
  '<div class="nuanceCard">'
  '<div class="nuanceHead"><span>语感刻度</span><small>语气 · 正式度 · 场景</small></div>'
  '<div class="nuanceRows">'
  f'<div class="nuanceRow"><span class="nuanceKey">语气</span><div class="nuanceVal"><div class="scaleTrack">{t_steps}</div><span class="nuanceNote">{escape(t["note"])}</span></div></div>'
  f'<div class="nuanceRow"><span class="nuanceKey">正式度</span><div class="nuanceVal"><div class="scaleTrack">{f_steps}</div><span class="nuanceNote">{escape(f["note"])}</span></div></div>'
  f'<div class="nuanceRow"><span class="nuanceKey">场景</span><div class="sceneTags">{chips}</div></div>'
  '</div></div>'
 )
def synonyms_panel(item):
 if not item or not item.get('synonyms'):return ''
 cards=[]
 for s in item['synonyms'][:3]:
  cards.append(
   '<div class="synCard">'
   f'<div class="synTop"><strong class="synWord">{escape(s["word"])}</strong><span class="synZh">{escape(s["zh"])}</span></div>'
   f'<p class="synDiff">{escape(s["diff"])}</p>'
   '</div>'
  )
 return '<h2>近义辨析</h2><div class="synGrid">'+''.join(cards)+'</div>'
def spread(c,n,top):
 raw,_,scene=n['Value'].partition('<br>')
 raw_parts=[_RE_TAG.sub('',x).strip() for x in raw.split('·') if x.strip()]
 freq=(raw_parts[0] if raw_parts else '').replace('词频约为','').replace('估计','').strip()
 val=(raw_parts[1] if len(raw_parts)>1 else '').replace('掌握价值','').strip()
 scene=_RE_TAG.sub('',scene).strip()
 fact_bits=[]
 if freq:fact_bits.append(f'<span title="通用英语定性估计">词频<strong>{escape(freq)}</strong></span>')
 if val:fact_bits.append(f'<span>掌握价值<strong class="score">{escape(val)}</strong></span>')
 where_html=f'<div class="where">常用场景<span>{escape(scene)}</span></div>' if scene else ''
 meta=f'<aside><div class="facts">{"".join(fact_bits)}</div>{where_html}</aside>'
 if n['Word'] in extra:meta=meta.replace('常用场景','选词来源').replace('通用英语定性估计','按 wordfreq 通用英语频率分档，学习价值按考试词表覆盖和搭配估计')
 w=n['Word']
 item=lex100.get(w)
 concept_plain=_RE_TAG.sub('',n['Concept']).strip()
 if item:
  zh_core=escape(item['zh'])
  is_usage_sentence=('。' in concept_plain) or bool(_RE_LATIN2.search(concept_plain))
  core_note=f'<p class="coreNote">{n["Concept"]}</p>' if concept_plain and is_usage_sentence else ''
 else:
  fallback_zh=tests[w][0] if w in extra else concept_plain
  zh_core=escape(fallback_zh) if fallback_zh else n['Concept']
  core_note=f'<p class="coreNote">{n["Concept"]}</p>' if (w in extra and concept_plain and concept_plain!=fallback_zh) else ''
 core_html=f'<section class="coreSense"><label>CORE SENSE　 核心语义</label><div class="coreChinese">{zh_core}</div><em class="coreEnglish">{n["Definition"]}</em>{core_note}</section>'
 nuance=nuance_panel(item)
 hint=mnemonics.get(w)
 memory=memory_diagram(hint,item) if (item or hint) else ''
 syn_html=synonyms_panel(item)
 compare='<h2>中英文语义差异</h2><article>'+n['Contrast']+'<p>'+n['Compare']+'</p></article>' if n['Contrast'] or n['Compare'] else ''
 use='<h2>常见表达与搭配</h2><article>'+n['Usage']+'</article>' if n['Usage'] else ''
 return (top+meta+core_html+nuance+memory+patterns(n)+syn_html+structure(n)+compare+use+'</main>')

float_css="""<style>
#lexFloat{position:fixed;left:0;top:0;z-index:9999;display:flex;flex-direction:row;flex-wrap:wrap;align-items:center;justify-content:flex-start;gap:6px;padding:7px 8px;background:#fff;border:1px solid #d7e4ea;border-radius:19px;box-shadow:0 5px 20px #18344524;user-select:none;max-width:98vw;max-height:97vh;font:15px "Microsoft YaHei UI";color:#234858;will-change:transform;contain:layout style}
#lexFloat.panel-open{opacity:1!important}
#lexFloat.panel-open button{opacity:var(--fa,1)}
#lexFloat button{box-sizing:border-box;margin:0;border:none;box-shadow:none;cursor:pointer;min-width:0;padding:0 6px;white-space:nowrap;width:clamp(64px,calc(96px * var(--fs)),18vw);height:clamp(32px,calc(45px * var(--fs)),12vh);font:600 min(4vh,calc(18px * var(--fs))) "Microsoft YaHei UI";border-radius:13px;background:#d2f3ec;color:#106957}
#lexFloat button[data-cmd="rate3"]{background:#e8eff9;color:#2d5684}#lexFloat button:last-of-type{background:#f5efe2;color:#795a29}
#lexFloat button.lfOption{background:#e6f0fa;color:#1a4b78}
#lexFloat button.lfSkip{background:#f9eee6;color:#8c481b}
#lexFloat button:hover{box-shadow:inset 0 0 0 2px #40998c80}
#lexFloat button.lfOption:hover{background:#c4efe9;color:#15594f}
main nav.grid>button.lexHover{background:#e5f6f2;border-color:#5ab8aa;color:#15594f}
#lexFloat #lfGrip{cursor:grab;touch-action:none;font:24px "Segoe UI";padding:0 4px;color:#557482;line-height:1}
#lexFloat #lfGrip:active{cursor:grabbing}
#lexFloat[data-detail="1"]>button:not([data-cmd="favorite"]){display:none}
#lexFloat button[hidden],#lexQuestionMain[hidden]{display:none!important}
#lexFloat[data-detail="1"] .lfTools button:not([hidden]){padding:0 12px;font-weight:600}
#lexFloat .lfTools{display:flex;gap:2px;width:auto}
#lexFloat .lfTools button{flex:1;width:auto;font:14px "Microsoft YaHei UI";height:30px;background:#edf4f7;color:#255267;white-space:nowrap;padding:0 4px}
#lfTrack{height:6px;background:#d9e3eb;width:94%;border-radius:6px;overflow:hidden}
#lfLevel{height:100%;background:linear-gradient(90deg,#249a89,#61d5bc);width:0;transition:width .08s}
#lfResult{font:14px/1.4 "Microsoft YaHei UI";max-width:148px;text-align:center;overflow-wrap:anywhere}
#lfPanel{position:absolute;top:calc(100% + 6px);background:white;border:1px solid #d7e4ea;border-radius:15px;box-shadow:0 4px 16px #18344520;padding:12px 16px;width:245px}
#lfPanel label{display:grid;grid-template-columns:59px 1fr 48px;align-items:center;height:34px;color:#27485c;font:15px "Microsoft YaHei UI";letter-spacing:0}
#lfPanel input{width:100%;accent-color:#238577;margin:0;cursor:pointer}#lfPanel output{text-align:right}
</style>"""

def floating(c,*,question):
 r=mw.reviewer
 if not question and getattr(r,'lex_pending',None):actions=btn(c,'continue','继续')
 elif not question and getattr(r,'lex_wrong',None)==c.id:actions=btn(c,'rate1','稍后再练')
 elif question and (step(c)==2 or getattr(r,'lex_quiz',None)):
  actions=btn(c,'answer','不会','lfSkip')+''.join(btn(c,'pick'+str(j),'ABCD'[k],'lfOption') for k,j in enumerate(r.lex_choices))
 else:actions=btn(c,'rate3','会了')+btn(c,'rate1','不会','lfSkip')+btn(c,'known','已掌握')+btn(c,'rate2','艰难想起')
 actions+=btn(c,'favorite',star(c))
 tools=btn(c,'undo','↶ 返回')
 if question and step(c)!=1:
  tools=btn(c,'detail','详细释义')+btn(c,'detailcontinue','继续学习').replace('<button ','<button hidden ')+tools
 actions+='<div class="lfTools">'+tools+'</div>'
 cfg=mw.pm.profile.get('lexFloat',[43,53,100,75])
 zoom='<div id="lexZoom" title="卡片显示比例，自动保存">'+btn(c,'smaller','−')+'<output id="lexZoomValue">'+str(scale())+'%</output>'+btn(c,'bigger','＋')+btn(c,'reset','复位')+'</div>'
 return zoom+"""<div id="lexFloat"><span id="lfGrip" title="拖动调整位置 · 点击调整大小和透明度">⠿</span>"""+actions+"""<div id="lfPanel" hidden><label>大小<input type="range" min="65" max="200" step="5"><output></output></label><label>透明度<input type="range" min="0" max="90" step="5"><output></output></label></div></div>
<script>(()=>{document.documentElement.dataset.lexScene='1';
if(!document.getElementById('lexBg')){const bg=document.createElement('div');bg.id='lexBg';bg.setAttribute('aria-hidden','true');document.body.prepend(bg);}
const f=document.getElementById('lexFloat'),g=f.querySelector('#lfGrip'),p=f.querySelector('#lfPanel'),[a,b]=p.querySelectorAll('input');
const options=document.querySelectorAll('main nav.grid>button');
f.querySelectorAll('.lfOption').forEach((el,i)=>{
 el.onpointerenter=()=>options[i]?.classList.add('lexHover');
 el.onpointerleave=()=>options[i]?.classList.remove('lexHover');
});
let [x,y,size,alpha]=CFG,drag=null,curL=0,curT=0,lastFs='',lastKey='';
a.value=size;b.value=100-alpha;
const clamp=(n,max)=>Math.max(0,Math.min(max,n));
// Anchor the first button to the full quiz row, even on short answer screens.
let rowWidth=0,rowHeight=0;
function measureQuizRow(){
 const fillers=[];
 const tools=f.querySelector('.lfTools');
 const count=f.querySelectorAll(':scope > button').length;
 for(let i=count;i<6;i++){
  const slot=document.createElement('button');
  slot.style.visibility='hidden';
  tools.before(slot);
  fillers.push(slot);
 }
 rowWidth=f.offsetWidth;
 rowHeight=f.offsetHeight;
 fillers.forEach(slot=>slot.remove());
}
function draw(){
 const fs=String(a.value/100);
 if(fs!==lastFs){f.style.setProperty('--fs',fs);lastFs=fs;}
 const fw=f.offsetWidth,fh=f.offsetHeight,vw=innerWidth,vh=innerHeight,op=(100-b.value)/100;
 const key=vw+'|'+vh+'|'+fw+'|'+fh+'|'+x+'|'+y+'|'+a.value+'|'+b.value+'|'+(p.hidden?1:0);
 if(key===lastKey)return;
 lastKey=key;
 measureQuizRow();
 curL=Math.round(clamp(vw*x/100-rowWidth/2,vw-rowWidth-4));
 curT=Math.round(clamp(vh*y/100-rowHeight/2,vh-rowHeight-4));
 f.style.transform='translate3d('+curL+'px,'+curT+'px,0)';
 f.style.setProperty('--fa',op);
 f.style.opacity=p.hidden?op:1;
 f.classList.toggle('panel-open',!p.hidden);
 if(!p.hidden){
  p.style.left=(Math.round(clamp(curL+(fw-279)/2,vw-285))-curL)+'px';
  p.style.top=curT+fh+110<vh?'calc(100% + 6px)':'-108px';
  a.nextElementSibling.value=a.value+'%';
  b.nextElementSibling.value=b.value+'%';
 }
}
function save(){pycmd('lex:CID:float,'+[Math.round(x),Math.round(y),a.value,100-b.value].join(','))}
for(const i of [a,b]){i.oninput=draw;i.onchange=save}
g.onpointerdown=e=>{g.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,curL,curT,false];e.preventDefault()};
g.onpointermove=e=>{if(!drag)return;let dx=e.clientX-drag[0],dy=e.clientY-drag[1];if(Math.abs(dx)+Math.abs(dy)<4&&!drag[4])return;drag[4]=true;
x=clamp((drag[2]+dx+rowWidth/2)*100/innerWidth,100);y=clamp((drag[3]+dy+rowHeight/2)*100/innerHeight,100);draw()};
g.onpointerup=()=>{if(!drag)return;if(drag[4])save();else p.hidden=!p.hidden;drag=null;draw()};
g.onpointercancel=()=>drag=null;
if(window.lexSizeObserver)window.lexSizeObserver.disconnect();
if(window.lexResizeHandler)window.removeEventListener('resize',window.lexResizeHandler);
const ro=window.lexSizeObserver=new ResizeObserver(()=>{if(!f.isConnected)ro.disconnect();else draw()});
ro.observe(f);
window.lexResizeHandler=()=>{if(!f.isConnected){window.removeEventListener('resize',window.lexResizeHandler);return;}draw()};
window.addEventListener('resize',window.lexResizeHandler);
draw()
})()</script>""".replace('CFG',json.dumps(cfg)).replace('CID',str(c.id))
from aqt.qt import QListWidget,QTextBrowser,QHBoxLayout,QVBoxLayout,QLineEdit,QPushButton,QApplication,QProcess
from pathlib import Path
from aqt.sound import av_player
def favorites():return mw.pm.profile.setdefault('lexSaved',{})
def star(c):return '★ 已收藏' if str(c.nid) in favorites() else '☆ 收藏'
def sync_star():
 r=mw.reviewer
 if mw.state=='review' and active(r.card):
  r.web.eval("document.querySelectorAll('#lexFloat [data-cmd=favorite]').forEach(e=>e.textContent="+json.dumps(star(r.card))+")")
def toggle(c):
 key=str(c.nid);items=favorites()
 if key in items:del items[key]
 else:items[key]=c.note()['Word']
 mw.pm.save();sync_star()
def book():
 d=QDialog(mw);d.setWindowTitle('生词本');d.resize(900,600)
 v=QVBoxLayout(d);search=QLineEdit();search.setPlaceholderText('搜索收藏的单词或短语');v.addWidget(search)
 row=QHBoxLayout();v.addLayout(row);lst=QListWidget();lst.setFixedWidth(240);row.addWidget(lst)
 detail=QTextBrowser();row.addWidget(detail);remove=QPushButton('取消收藏');v.addWidget(remove)
 d.setStyleSheet('QListWidget,QTextBrowser,QLineEdit,QPushButton{font:17px "Microsoft YaHei UI";padding:10px;border:1px solid #b9cfd8;border-radius:9px} QListWidget::item{padding:9px}')
 keys=[]
 def fill(*args):
  lst.clear();keys.clear()
  for k,w in reversed(list(favorites().items())):
   if search.text().lower() in w.lower():keys.append(k);lst.addItem(w)
  remove.setEnabled(bool(keys))
  if keys:lst.setCurrentRow(0)
  else:detail.setPlainText('没有匹配的收藏' if favorites() else '点悬浮窗里的 ☆ 收藏，就能在这里复习。')
 def select(i):
  if i<0:return
  try:n=mw.col.get_note(int(keys[i]))
  except Exception:detail.setPlainText('原卡已移除');return
  w=n['Word'];item=lex100.get(w)
  zh=escape(item['zh']) if item else escape(tests[w][0] if w in extra else re.sub('<[^>]*>','',n['Concept']).strip())
  syn_block=synonyms_panel(item) if item else ('<h2>辨析</h2>'+n['Contrast']+'<p>'+n['Compare']+'</p>' if n['Contrast'] or n['Compare'] else '')
  detail.setHtml('<style>footer{font-size:20px;color:#111}b,h1,.exTarget,.exZhTarget,.synWord{color:#1b5ec4;font-weight:700}.exColloc,.coreZh,.synZh{color:#ba3841;font-weight:600}.exLine,.exAux{color:#111}h2{font-size:19px}</style><h1>'+escape(w)+'</h1>/'+escape(n['IPA'])+'/　'+escape(n['POS'])+'<p class="coreZh">'+zh+'</p><p>'+n['Definition']+'</p>'+patterns(n,interactive=False)+syn_block+structure(n)+'<h2>常见表达与搭配</h2>'+n['Usage'])
 def drop():
  if lst.currentRow()>=0:
   favorites().pop(keys[lst.currentRow()],None);mw.pm.save();sync_star();fill()
 lst.currentRowChanged.connect(select);search.textChanged.connect(fill);remove.clicked.connect(drop);fill();d.exec()
proc=None
last=None
serial=0
rail_css="""<style>
#micRail{position:fixed;left:min(calc(100% - 94px),calc(50% + min(23vw,590px) - 41px));bottom:calc(34vh + 190px);width:82px;display:flex;align-items:center;flex-direction:column;gap:9px;z-index:1100;font:600 15px "Microsoft YaHei UI";color:#285369;opacity:1;will-change:transform;transform:translateZ(0);contain:layout style}
#micRail button{cursor:pointer;background:white;color:#205569;border:1px solid #bed5df;font:600 14px "Microsoft YaHei UI";border-radius:12px;box-shadow:none;width:80px;margin:0;padding:9px 0;min-width:0}
#micRail button:hover{background:#dff5f0}
#micRail svg{display:block;margin:0 auto 5px}
#micGauge{width:20px;height:clamp(90px,calc(66vh - 425px),460px);background:#dbe5ed;border-radius:10px;overflow:hidden;display:flex;align-items:end;position:relative}
#micGauge:after{content:"";position:absolute;inset:0;background:repeating-linear-gradient(0deg,transparent 0 7px,#ffffffdd 7px 9px)}
#micFill{width:100%;height:0;background:linear-gradient(to top,#209881,#49cdb1 70%,#f0b261);transition:height .09s linear}
#micDb{font:600 16px "Segoe UI";color:#176858}
.nightMode #micRail,.nightMode #micDb{color:#afe4de}
@media(max-width:2050px){#micRail{left:min(calc(100% - 94px),calc(50% + 475px))}} @media(max-width:1100px){body.card main{margin-left:18px;margin-right:106px}} @media(max-height:800px){#micRail{top:8px;bottom:auto;gap:4px}#micGauge{height:16vh}}
</style>"""
reviewer_styles=reviewer_landscape+theme+float_css+rail_css
def rail(c):
 return """<div id="micRail"><button data-cmd="mic" onclick="pycmd('lex:CID:mic')"><svg width="22" height="26" viewBox="0 0 24 28" stroke="currentColor" stroke-width="2" fill="none"><rect x="8" y="2" width="8" height="15" rx="4"/><path d="M4 12a8 8 0 0 0 16 0M12 20v5m-5 0h10"/></svg><span id="micSwitch">开启语音</span></button><span id="micState">已关闭</span><div id="micGauge"><div id="micFill"></div></div><span id="micDb" title="输入电平 dBFS">— dB</span><span id="micMonitor" style="text-align:center;font-size:14px">语音关闭</span></div>""".replace('CID',str(c.id))
testing=False
def meter(label,v=0,db=None):
 if mw.state!='review':return
 args=[label,v,str(db)+' dB' if db is not None else '— dB','关闭语音' if wanted and not testing else '开启语音',('选一至选四' if step(mw.reviewer.card)==2 and mw.reviewer.state=='question' else '千问 1.7B') if proc and mw.reviewer.card else ('最大化启用' if wanted else '语音关闭')]
 mw.web.eval("""(()=>{let root=document.querySelector('#micRail');if(!root)return;
 const [label,v,db,sw,test]=ARGS;
 root.querySelector('#micState').textContent=label;root.querySelector('#micFill').style.height=v+'%';
 root.querySelector('#micDb').textContent=db;root.querySelector('#micSwitch').textContent=sw;root.querySelector('#micMonitor').textContent=test})()""".replace('ARGS',json.dumps(args)))
def status(label):
 meter(label)
 mw.toolbar.web.eval("document.getElementById('lexmic')?.replaceChildren("+json.dumps(label)+")")
wanted=False
def unload():
 global proc,last
 old=proc;last=None
 if old:
  old.write(b'exit\n')
  if old.state()!=QProcess.ProcessState.NotRunning and not old.waitForFinished(300):
   old.kill();old.waitForFinished(900)
  if old.state()!=QProcess.ProcessState.NotRunning:
   QTimer.singleShot(200,lambda:unload() if proc is old and not wanted else None)
   return
  proc=None
  old.deleteLater()
def stopmic(*a):
 global wanted
 wanted=False;poll.stop();unload();status('语音关' if proc is None else '关闭中')
def mic_toggle():
 from aqt.utils import tooltip
 tooltip('语音功能需要另行配置本地语音服务')

def startmic():
 from aqt.utils import tooltip
 tooltip('语音功能需要另行配置本地语音服务')

def direct(key):
 r=mw.reviewer;c=r.card
 if key=='stop':mic_toggle();return
 if key=='undo':backtrack();return
 if getattr(r,'lex_detail_open',False):
  if key=='continue':message((False,None),'lex:'+str(c.id)+':detailcontinue',r)
  return
 if key=='favorite':
  if str(c.nid) not in favorites():toggle(c)
  feedback(c,'已收藏')
  return
 if getattr(r,'lex_wrong',None)==c.id:
  if key not in ('continue','rate1','rate3'):return
  key='rate1'
 elif getattr(r,'lex_pending',None):
  if key not in ('continue','rate3'):return
  key='continue'
 elif r.state=='question' and (step(c)==2 or getattr(r,'lex_quiz',None)):
  if key.startswith('opt'):key='pick'+str(r.lex_choices[int(key[-1])])
  elif key in ('rate1','answer','rate2'):key='answer'
  else:banner('请说选一至选四，或说不会、忘了');return
 elif key=='answer' and r.state=='question':r._showAnswer();return
 elif key=='continue':return
 elif key not in ('rate1','rate2','rate3','known'):return
 message((False,None),'lex:'+str(c.id)+':'+key,r)
def tick():
 global serial,last,heartbeat
 if not wanted:return
 if proc is None:startmic();return
 if proc.state()==QProcess.ProcessState.NotRunning:
  stopmic();banner('千问或麦克风启动失败');return
 r=mw.reviewer;c=r.card
 ok=mw.state=='review' and QApplication.activeWindow()==mw and r.state in ('question','answer') and not getattr(r,'lex_busy',False) and active(c) and av_player.current_player is None
 token=(c.id,r.state,getattr(r,'lex_quiz',None)[1] if getattr(r,'lex_quiz',None) else None) if ok else 'monitor'
 if token!=last:
  heartbeat=time.monotonic();serial+=1;last=token;proc.write(((str(serial) if ok else 'monitor')+'\n').encode());status('语音准备中' if ok else '语音待机')
 if not ok:pass
 elif time.monotonic()-heartbeat>2.5:status('无音频数据')
 while proc and proc.canReadLine():
  data=bytes(proc.readLine()).decode().split()
  if not ok and len(data)==2 and data[0]=='monitor' and data[1].startswith('db'):
   db=int(data[1][2:]);meter('朗读中' if av_player.current_player else '仅收音',max(0,min(100,round((db+70)*1.55))),db)
  if not ok or len(data)!=2 or data[0]!=str(serial):continue
  if data[1].startswith('db'):
   heartbeat=time.monotonic();db=int(data[1][2:]);meter('测试中' if testing else ('正在听' if db<-56 else '有声音'),max(0,min(100,round((db+70)*1.55))),db)
  elif data[1]=='ready':status('测试中' if testing else '正在听')
  elif data[1]=='busy':status('识别中')
  elif data[1]=='reject':banner('没听清 · 未作答',1100)
  elif not testing:
   serial+=1;last=None;proc.write(b'\n');direct(data[1]);break
poll=QTimer(mw);poll.timeout.connect(tick)
h.profile_will_close.append(stopmic)
def leave(new,old):
 if old=='review' and new!='review' and wanted:stopmic()
h.state_did_change.append(leave)

import time
recent=''
heartbeat=0
undo_step=None
def feedback(c,label):
 global recent
 recent=c.note()['Word']+' · '+label
 banner(recent)
def banner(text,ms=1800):
 mw.web.eval("""(()=>{
 const el=document.getElementById('lexNotice')||document.createElement('div');
 el.id='lexNotice';el.setAttribute('role','status');el.textContent="""+json.dumps(text)+""";
 el.style.cssText='position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;pointer-events:none;background:#123d52;color:white;font:600 24px/1.45 "Microsoft YaHei UI";border-radius:16px;padding:14px 30px;box-shadow:0 6px 26px #132f4933;text-align:center;width:max-content;max-width:85vw';
 document.body.appendChild(el);clearTimeout(window.lexNoticeTimer);window.lexNoticeTimer=setTimeout(()=>el.remove(),"""+str(ms)+""")})()""")
# Each answered logical question has its own undo entry. Anki only creates
# a scheduler undo entry when a whole card is graded.
from copy import deepcopy

def undo_history(r):
 if not hasattr(r,'lex_undo_history'):r.lex_undo_history=[]
 return r.lex_undo_history

def _snapshot_local(r,c,sense=None):
 qmap=mw.pm.profile.get('floraSenseQuiz',{})
 cid_s=str(c.id)
 return {
  'cid':c.id,
  'sense':sense,
  'record':deepcopy(qmap[cid_s]) if cid_s in qmap else None,
  'record_existed':cid_s in qmap,
  'learn_state':deepcopy(learn_state_raw(c.id)),
  'recent_history':deepcopy(recent_history_list()),
  'queue':deepcopy(r._v3.queued_cards),
  'backend':None,
  'grade':getattr(r,'lex_review_grade',None),
  'badge':getattr(r,'lex_group',''),
  'practice':getattr(r,'lex_practice',None),
  'hint':getattr(r,'lex_hint',False),
  'budget':practice_budget().copy(),
 }

def save_local_undo(r,c):
 undo_history(r).append(_snapshot_local(r,c,sense=None))

def save_quiz_undo(r,c,key):
 undo_history(r).append(_snapshot_local(r,c,sense=key))

def remember(c,extra_undo=None):
 global undo_step
 r=mw.reviewer
 previous=mw.col.undo_status().last_step
 entries=undo_history(r)
 if entries and entries[-1]['cid']==c.id and entries[-1]['sense'] is not None and entries[-1]['backend'] is None and entries[-1].pop('final',False):
  entry=entries[-1]
 else:
  entry=_snapshot_local(r,c,sense=None)
  entries.append(entry)
 if extra_undo:entry.update(extra_undo)
 entry['waiting']=previous
 undo_step=None

def mark_answer_undo(r,c,ease):
 entries=undo_history(r)
 if entries and entries[-1]['cid']==c.id and 'waiting' in entries[-1]:
  entry=entries[-1]
  repo_step=entry.pop('repo_step',None)
  if repo_step is not None and mw.col.undo_status().last_step>repo_step:
   mw.col.merge_undo_entries(repo_step)
  step_id=mw.col.undo_status().last_step
  if step_id>entry['waiting']:
   entry.pop('waiting')
   entry['backend']=step_id

def on_card_answered(r,c,ease):
 mark_answer_undo(r,c,ease)
 graded_quiz=getattr(r,'lex_review_grade',None)
 r.lex_review_grade=None
 r.lex_review_card_id=None
 if not active(c) or ease<=0:return
 now=time.time()
 if not graded_quiz:
  # A whole-word rating only identifies a specific meaning on single-sense cards.
  senses=quick_senses(c.note()['Word'])
  if len(senses)<=1:
   key=next(iter(senses),'__default__')
   stat=quick_record(c)['stats'].setdefault(key,{})
   signal={1:'unknown',2:'hard'}.get(ease,'correct')
   update_weight(stat,signal,now,hinted=getattr(r,'lex_hint',False))
 record_turn(c.id,now)
 if c.type==1:
  st=ensure_learn_state(c,now)
  st['stage']=3
  st['r2_done']=True
  st['graded']=True
  st['graduated']=False
  st['last_ts']=now
  mw.pm.save()
 elif c.type>=2:
  st=learn_state_raw(c.id)
  if st is not None:
   st['stage']=3
   st['r2_done']=True
   st['graded']=True
   st['graduated']=True
   st['last_ts']=now
  mw.pm.save()

h.reviewer_did_answer_card.append(on_card_answered)
h.profile_did_open.append(lambda:ensure_native_steps(mw.col))

def backtrack():
 global undo_step,recent
 r=mw.reviewer
 if mw.state!='review' or r.state=='transition':return
 entries=undo_history(r)
 if not entries:
  if r.state=='answer' and active(r.card):
   reset(r.card);r._showQuestion();return
  banner('没有可撤销的学习操作');return
 entry=entries[-1]
 if 'waiting' in entry:
  step_id=mw.col.undo_status().last_step
  if step_id>entry['waiting']:
   entry.pop('waiting')
   entry['backend']=step_id
  else:
   return
 if entry['backend'] is not None:
  if mw.col.undo_status().last_step!=entry['backend']:
   banner('学习记录已变化，无法撤销此题');return
  mw.col.undo()
  mw.update_undo_actions()
 cid_s=str(entry['cid'])
 qmap=mw.pm.profile.setdefault('floraSenseQuiz',{})
 if entry.get('record_existed'):
  qmap[cid_s]=deepcopy(entry['record'])
 elif 'record_existed' in entry:
  qmap.pop(cid_s,None)
 elif entry.get('record') is not None:
  qmap[cid_s]=deepcopy(entry['record'])
 lstates=learn_states()
 if entry.get('learn_state') is not None:
  lstates[cid_s]=deepcopy(entry['learn_state'])
 elif 'learn_state' in entry:
  lstates.pop(cid_s,None)
 if 'recent_history' in entry:
  mw.pm.profile['floraRecentHistory']=deepcopy(entry['recent_history'])
 if 'budget' in entry:mw.pm.profile['floraPracticeBudget']=entry['budget'].copy()
 if 'master_day' in entry:
  if entry['master_day'] is None:mw.pm.profile.pop('lexMasterDay',None)
  else:mw.pm.profile['lexMasterDay']=deepcopy(entry['master_day'])
 if 'known_cards' in entry:
  mw.col.set_config('floraKnownCards',deepcopy(entry['known_cards']))
 if 'checkin_dates' in entry:
  mw.col.set_config('floraCheckinDates',deepcopy(entry['checkin_dates']))
 mw.pm.save()
 entries.pop()
 r.lex_busy=False
 r.lex_quiz=None
 r.lex_detail_open=False
 r.lex_detail_continue=None
 r.lex_review_grade=None
 r.lex_review_card_id=None
 r.lex_restore_entry=entry
 r.nextCard()
 banner('已返回 '+r.card.note()['Word'] if r.card else '已返回上一题')



structures={
'rule out':('PV 短语动词','out 是小品词','<b>rule</b>（动词）＋ <b>out</b>（小品词）','这里可以把候选解释想成一个集合。把某个解释移到集合之外，它就不再参与考虑。这个“向外”的意象能帮助记忆，整个短语的意思仍要结合惯用法来学。','看代词位置。可以说 rule out the possibility，也可以说 rule the possibility out。换成 it 时说 <b>rule it out</b>。it 是整个短语动词的宾语，out 不带这个宾语。'),
'on the fence':('PP 介词短语 · 习语','on 是介词','<b>on</b>（介词）＋ <b>the fence</b>（名词短语）','想象一个人坐在篱笆顶上，身体由篱笆支撑，两脚还没有落到任何一边。on 表示在上面，恰好保留了“两边都没选”的画面。','<b>on the fence</b> 整体作表语，如 I’m still on the fence. 换成 by the fence 只表示在篱笆旁边。后接 <b>about</b> 时，它另引出犹豫的事情，如 about moving。'),
'accommodate':('动词搭配','to 是介词','<b>accommodate oneself</b> ＋ <b>to</b> ＋ 适应的对象','to 指向调整所对准的外部条件。改变的是自己，环境是参照点。','accommodate oneself <b>to a new routine</b> 中的 to 引出名词短语。表示满足请求时，直接说 accommodate a request。'),
'preclude':('动词搭配','from 是介词','<b>preclude</b> ＋ 人 ＋ <b>from doing something</b>','from 可以表示隔开。这里的条件让某人无法参与某项活动，和 prevent somebody from doing something 的结构相近。','from 后面可接动名词，如 preclude us <b>from extending</b> the study。'),
'discrepancy':('名词搭配','between 是介词','<b>a discrepancy</b> ＋ <b>between A and B</b>','between 把两份本该吻合的信息放在一起比较。若只交代在哪些材料里发现出入，用 in。','比较两个数值用 between the two figures。指出记录里有出入用 <b>in the records</b>。'),
'tenuous':('名词搭配','between 是介词','<b>a tenuous link</b> ＋ <b>between A and B</b>','between 引出联系的两端。这里带出介词的是 link，tenuous 只说明这层联系有多弱。','已知其中一端时，可以只点明另一端，如 a tenuous link <b>with the past</b>。'),
'concession':('固定搭配','to 是介词','<b>make concessions</b> ＋ <b>to somebody</b>','to 引出让步的对象。换成 on 时，引出的就是作出让步的议题。','make concessions <b>to the union</b> 是向工会让步，<b>on pay</b> 是在薪酬问题上让步。'),
'mitigate':('动词搭配','of 是介词','<b>mitigate</b> ＋ <b>the impact of something</b>','of 把影响和它的来源连起来，属于 impact 后面的成分。mitigate 直接接要减轻的影响。','the impact <b>of heat</b> 指高温造成的影响，the impact <b>on crops</b> 指农作物受到的影响。')}
def structure(n):
 entry=structures.get(n['Word'])
 if not entry:
  gram=extra.get(n['Word'],{}).get('grammar')
  return '<h2>结构与用法</h2><article>'+escape(gram)+'</article>' if gram else ''
 kind,role,pattern,why,check=entry
 return '<h2>结构与用法</h2><article><strong>'+kind+'　·　'+role+'</strong><p>'+pattern+'</p><p>'+why+'</p><blockquote>'+check+'</blockquote></article>'

frames={
'accommodate':['accommodate 若干人','accommodate 某人的请求','accommodate 某人 in 某处','accommodate oneself to 某事'],
'qualify':['qualify 某个说法'],
'mitigate':['mitigate the effects of 某事'],
'tenuous':['a tenuous link between 甲 and 乙','a tenuous grip on 某物'],
'concession':['make concessions to 某人','grant 某人 a concession to do 某事','a concession that ＋ 从句','offer concessions for 某类人'],
'preclude':['preclude 某人 from doing 某事'],
'discrepancy':['a discrepancy between 甲 and 乙'],
'equivocal':['evidence for 某事 remains equivocal','give an equivocal answer'],
'rule out':['rule out 某种可能 / rule it out'],
'on the fence':['be on the fence about 某事 / doing 某事']}
sense_pos={
 'accommodate':['vt. 及物动词']*3+['v. 反身用法'],
 'qualify':['vt. 及物动词'],'preclude':['vt. 及物动词'],'mitigate':['vt. 及物动词'],
 'rule out':['phr. v. 短语动词'],'on the fence':['PP 介词短语'],
 'tenuous':['adj. 形容词']*2,'equivocal':['adj. 形容词']*2,
 'concession':['n. 名词']*4,'discrepancy':['n. 名词']}
for word,row in extra.items():
 frames[word]=row['frames']
 sense_pos[word]=row['pos']
def format_example_block(item=None, raw_en='', raw_zh='', interactive=True, ex=None):
 if ex is None and item and item.get('example'):
  ex=item['example']
 if ex:
  cls_map={'t':'exTarget','c':'exColloc','a':'exAux'}
  line=''.join(f'<span class="{cls_map.get(r,"exAux")}">{escape(txt)}</span>' for txt,r in ex['segments'])
  parts=ex.get('zh_segments',[])
  if parts and ''.join(txt for txt,_ in parts)==ex['zh']:
   zh=''.join(f'<span class="exZhTarget">{escape(txt)}</span>' if role=='t' else escape(txt) for txt,role in parts)
  else:
   zh=escape(ex['zh'])
 else:
  line=_RE_BOLD.sub(lambda m:'<span class="exTarget">'+m[1]+'</span>',raw_en)
  zh=''.join(f'<span class="exZhTarget">{escape(_RE_TAG.sub("",part))}</span>' if i%2 else escape(_RE_TAG.sub("",part)) for i,part in enumerate(_RE_BOLD.split(raw_zh)))
 if not interactive:
  return f'<blockquote class="lexExample"><p class="exLine">{line}</p><footer>{zh}</footer></blockquote>'
 return (
  '<blockquote class="lexExample">'
  f'<p class="exLine">{line}</p>'
  f'<div class="exTrans"><span class="exZhText">{zh}</span></div>'
  '</blockquote>'
 )
def ranked_senses(word, senses):
 ranks=sense_ranks.get(word,{})
 pairs=[(ranks.get(str(i)+'|'+sense['zh'],0),sense) for i,sense in enumerate(senses)]
 return sorted(pairs,key=lambda pair:-abs(pair[0]))

def frequency_hint(score,count,interactive):
 if not score:return ''
 level=abs(score)
 label='仅收录此义' if count==1 else ('','较少见','较常见','常见')[level]
 caution='<em>易误解</em>' if score<0 else ''
 if not interactive:return '　'+('易误解 · ' if score<0 else '')+label
 meter=f'<i aria-hidden="true" style="--fill:{level*100/3:.1f}%"></i>' if count>1 else ''
 return f'<span class="senseMeter">{caution}{meter}{label}</span>'

def patterns(n, interactive=True):
 w=n['Word']
 item=lex100.get(w)
 legend='<span class="exLegend"><span class="lgT">蓝 目标词</span><span class="lgC">红 搭配</span></span>'
 if item and isinstance(item.get('senses'),list) and item['senses']:
  ordered=ranked_senses(w,item['senses'])
  if len(ordered)>1 and w in sense_ranks:
   legend=legend.replace('<span class="lgT">','<span title="按本词各义在考试阅读中的相对常见度估算，兼顾学术、新闻和通用英语">专八 · 雅思阅读频率估算</span><span class="lgT">')
  heading='主要义项' if len(item['senses'])>1 else '典型用法'
  head=f'<div class="lexHeadRow"><h2>{heading}</h2>{legend}</div>' if interactive else f'<h2>{heading}</h2>'
  blocks=[]
  for idx,(score,s) in enumerate(ordered,1):
   hint=frequency_hint(score,len(ordered),interactive)
   pos_html='<span class="lexPOS" style="display:inline-block;margin:0 .7em;color:#14645f;background:#e6f5f2;padding:0 .48em;border-radius:6px;font:600 .92em/1.6 Segoe UI,Microsoft YaHei UI">'+escape(s['pos'])+'</span>'
   frame_html=('<span class="lexPattern" style="display:inline-block;color:#bd3442;font:600 1.05em/1.5 Segoe UI,Microsoft YaHei UI;margin:0 1em">'+escape(s['frame'])+'</span>') if s.get('frame') else ''
   ex_html=format_example_block(ex=s['example'],interactive=interactive)
   sep=' ' if not interactive else ''
   fsep=('　' if not interactive else '') if frame_html else ''
   row=f'<strong>{idx:02d}{sep}{pos_html}{sep}{escape(s["zh"])}</strong>{fsep}{frame_html}{hint}'
   if interactive:row=f'<div class="senseLine">{row}</div>'
   blocks.append(f'<article>{row}{ex_html}</article>')
  return head+''.join(blocks)
 tags=iter(sense_pos.get(w,[]))
 def tag(m):
  pos=next(tags,n['POS'])
  return m[1]+'<span class="lexPOS" style="display:inline-block;margin:0 .7em;color:#14645f;background:#e6f5f2;padding:0 .48em;border-radius:6px;font:600 .92em/1.6 Segoe UI,Microsoft YaHei UI">'+escape(pos)+'</span>'
 senses=_RE_SENSE_NUM.sub(tag,n['Senses'])
 it=iter(frames.get(w,[]))
 def add(m):
  f=next(it,None)
  return m[0] if not f else m[1]+'<span class="lexPattern" style="display:inline-block;color:#bd3442;font:600 1.05em/1.5 Segoe UI,Microsoft YaHei UI;margin:0 1em">'+escape(f)+'</span>'+m[2]
 senses=_RE_SENSE_FRAME.sub(add,senses)
 senses=_RE_H2.sub(lambda m:f'<div class="lexHeadRow"><h2>{m[1]}</h2>{legend}</div>',senses,count=1)
 used_custom=[False]
 def repl_bq(m):
  if item and not used_custom[0]:
   used_custom[0]=True
   return format_example_block(item=item,interactive=interactive)
  return format_example_block(raw_en=m[1],raw_zh=m[2],interactive=interactive)
 senses=_RE_BQ.sub(repl_bq,senses)
 return senses

from anki.cards import Card
from aqt.reviewer import Reviewer,V3CardInfo

def block_queue(col,root):
 ensure_native_steps(col)
 prune_learn_states(col)
 sched=col.sched
 q=sched.get_queued_cards(fetch_limit=64)
 if col.decks.selected()!=root:return q,''
 did=selected()
 extra_slots=replacement_count(col,did,q.new_count)
 if extra_slots and not q.new_count:
  previous=col.undo_status()
  for deck_id in (root,did):
   col._backend.extend_limits(deck_id=deck_id,new_delta=extra_slots,review_delta=0)
  if previous.last_step and col.undo_status().last_step>previous.last_step and any(
      label in previous.undo.lower() for label in ('回答','暂停','搁置','suspend','answer')):
   col.merge_undo_entries(previous.last_step)
  q=sched.get_queued_cards(fetch_limit=64)
 else:
  q.new_count+=extra_slots
 if not q.cards:return q,''
 top=q.cards[0].card
 if top.ctype in (2,3):return q,'到期复习'
 start=max((sched.day_cutoff-86400)*1000,col.get_config('floraPlanStart',0))
 cur_day=int(sched.today)
 book_ids=[x.id for x in col.decks.all_names_and_ids() if x.name.startswith('每日学习::')]
 if not book_ids:return q,''
 book_id_set=set(book_ids)
 ids=','.join(str(x) for x in book_ids)
 rows=col.db.all(f"""select c.id,c.type,c.queue,min(case when r.type=0 and r.lastIvl=0 and r.ease>0 then r.id end) firstseen,max(r.id)
 from cards c left join revlog r on r.cid=c.id and r.id>=? and r.ease>0
 where c.did in ({ids}) and c.queue>=0 and c.type>0
 group by c.id having firstseen is not null or c.type=1 order by firstseen,c.id""",start)
 states=learn_states()
 earlier=[]
 earlier_ids=set()
 today_map={}
 for cid,ctype,cqueue,firstseen,lastrev in rows:
  st=states.get(str(cid))
  st_last=int((st.get('last_ts',0) if st else 0)*1000)
  last_ts=max(lastrev or 0,st_last)
  if firstseen is None and ctype==1:
   ord_ts=int(st['first_ts']*1000) if st and st.get('first_ts') else (last_ts or cid)
   earlier.append((cid,ctype,cqueue,ord_ts,last_ts,True))
   earlier_ids.add(cid)
  elif firstseen is not None:
   st_first=int(st['first_ts']*1000) if st and st.get('first_ts') else firstseen
   ord_ts=min(firstseen,st_first)
   today_map[cid]=(cid,ctype,cqueue,ord_ts,last_ts,ctype==1)
 if q.new_count>0:
  for key,st in states.items():
   cid=int(key)
   if cid in today_map or cid in earlier_ids:continue
   row=col.db.first('select did,type,queue from cards where id=?',cid)
   if not row:continue
   cdid,ctype,cqueue=row
   if cdid!=did or cqueue<0 or ctype!=0:continue
   ord_ts=int(st.get('first_ts',0)*1000)
   last_ts=int(st.get('last_ts',0)*1000)
   if int(st.get('day',cur_day))<cur_day:
    earlier.append((cid,0,0,ord_ts,last_ts,True))
    earlier_ids.add(cid)
   else:
    today_map[cid]=(cid,0,0,ord_ts,last_ts,True)
 today_list=sorted(today_map.values(),key=lambda x:(x[3],x[0]))
 earlier.sort(key=lambda x:(x[3],x[0]))
 active_local_new_ids={x[0] for x in today_list if x[1]==0} | {x[0] for x in earlier if x[1]==0}
 untouched_new_budget=max(0,q.new_count-len(active_local_new_ids))
 groups=[today_list[i:i+10] for i in range(0,len(today_list),10)]
 current=next((i for i,g in enumerate(groups) if any(x[5] for x in g) or len(g)<10),len(groups))
 group=groups[current] if current<len(groups) else []
 pending=[x for x in group if x[5]]
 total=min(10,len(group)+untouched_new_budget)
 badge=f'第 {current+1} 组 · 已完成 {len(group)-len(pending)}/{total}' if total else ''
 if earlier:
  pending=earlier[:10];badge='接续上次学习'
 def place_card(cid,ctype):
  if q.cards[0].card.id==cid:return
  item=next((x for x in q.cards if x.card.id==cid),None)
  if item is not None:q.cards[0].CopyFrom(item);return
  if ctype==1:
   learning=sched.get_queued_cards(fetch_limit=1000,intraday_learning_only=True)
   item=next((x for x in learning.cards if x.card.id==cid),None)
   if item is not None:q.cards[0].CopyFrom(item);return
  target=col.get_card(cid)
  queued=q.cards[0]
  queued.card.CopyFrom(target._to_backend_card())
  queued.states.CopyFrom(col._backend.get_scheduling_states(target.id))
  queued.queue=q.NEW if target.type==0 else q.LEARNING
 def place_untouched_new():
  if q.cards[0].card.ctype==0 and q.cards[0].card.id not in active_local_new_ids:return True
  other=next((x for x in q.cards if x.card.ctype==0 and x.card.id not in active_local_new_ids),None)
  if other is not None:q.cards[0].CopyFrom(other);return True
  for cid in col.db.list('select id from cards where did=? and queue=0 and type=0 order by due,id limit 64',did):
   if cid not in active_local_new_ids:
    place_card(cid,0);return True
  return False
 if not pending:
  place_untouched_new()
  return q,badge
 # Keep a gap of at least three intervening items while adding new words.
 candidates={x[0]:x for x in pending}
 rev_hist=col.db.all('select id,cid from revlog where ease>0 and id>=? order by id desc limit 8',start)
 local_hist=[(int(e['ts']*1000),e['cid']) for e in recent_history_list() if int(e.get('day',cur_day))==cur_day]
 merged_hist=sorted(rev_hist+local_hist,key=lambda p:p[0],reverse=True)
 history=[]
 for _,hcid in merged_hist:
  if not history or history[-1]!=hcid:
   history.append(hcid)
  if len(history)>=4:break
 recent=history[:3]
 can_add=not earlier and len(group)<10 and untouched_new_budget>0
 records=mw.pm.profile.get('floraSenseQuiz',{})
 def last_seen(row):
  rec=records.get(str(row[0]),{})
  return max(row[4] or 0,int(rec.get('last',0)*1000)),row[0]
 oldest=min(pending,key=last_seen)
 if can_add and (oldest[0] in recent or len(group)<3 or (history and history[0] in candidates and candidates[history[0]][3]!=candidates[history[0]][4])):
  if place_untouched_new():return q,badge
 place_card(oldest[0],oldest[1])
 return q,badge

_original_fetch=Reviewer._get_next_v3_card
def fetch_block(self):
 self.lex_practice=None
 self.lex_hint=False
 self.lex_group=''
 self.lex_review_grade=None
 self.lex_review_card_id=None
 entry=getattr(self,'lex_restore_entry',None)
 if entry:
  self.lex_restore_entry=None
  q=entry['queue']
  restored=mw.col.get_card(entry['cid'])
  q.cards[0].card.CopyFrom(restored._to_backend_card())
  q.cards[0].states.CopyFrom(mw.col._backend.get_scheduling_states(restored.id))
  q.cards[0].queue=q.NEW if restored.type==0 else (q.LEARNING if restored.type in (1,3) else q.REVIEW)
  self._v3=V3CardInfo.from_queue(q)
  self.card=restored
  self.card.start_timer()
  self.lex_group=entry['badge']
  self.lex_restore_sense=entry['sense']
  self.lex_practice=entry.get('practice')
  self.lex_hint=entry.get('hint',False)
  if entry['grade']:
   self.lex_review_card_id=restored.id
   self.lex_review_grade=entry['grade']
  return
 if not mw.col.decks.id_for_name('每日学习') or mw.col.decks.selected()!=root_id():
  return _original_fetch(self)
 q,self.lex_group=block_queue(mw.col,root_id())
 if not q.cards or q.cards[0].card.ctype not in (2,3):
  practice=due_practice(mw.col,time.time())
  if practice:
   card,self.lex_practice=practice
   self.lex_group='延迟巩固'
   # Build only a display queue. The scheduler never receives a practice answer.
   q.cards.clear()
   item=q.cards.add()
   item.card.CopyFrom(card._to_backend_card())
   item.states.CopyFrom(mw.col._backend.get_scheduling_states(card.id))
   item.queue=q.REVIEW
 if not q.cards:return
 self._v3=V3CardInfo.from_queue(q)
 self.card=Card(mw.col,backend_card=self._v3.top_card().card)
 self.card.start_timer()
Reviewer._get_next_v3_card=fetch_block
