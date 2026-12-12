// Test process. Production inbox logic and HTTP retrieval use their normal implementations.
import {join} from 'node:path';
import {makeApp} from '../../task2-inbox-agent/dist/api.js';
import {Gemini} from '../../task2-inbox-agent/dist/gemini.js';
import {knowledgeClient} from '../../task2-inbox-agent/dist/clients.js';
import {Store} from '../../task2-inbox-agent/dist/store.js';
import {Inbox} from '../../task2-inbox-agent/dist/service.js';
import assert from 'node:assert/strict';

async function providerReply(url,init){
  assert.match(String(url), /^https:\/\/generativelanguage\.googleapis\.com\//);
  const request=JSON.parse(init.body);
  const required=request.generationConfig.responseJsonSchema.required;
  let value;
  if(required.includes('category')){
    value={category:'how_to',risk:'low',urgency:'routine',ambiguous:false,
      intent:'Locate city filter',summary:'Enable city filter',requiredAction:'Provide steps',question:'Configure city filter'};
  }else{
    const input=JSON.parse(request.contents[0].parts[0].text);
    assert.match(input.evidence.sources[0].url,/\/escalations\/\d+\/versions\/1$/);
    value={draft:input.evidence.answer,citations:[1],needsHuman:false,followUp:'Check the configuration.'};
  }
  return Response.json({modelVersion:'mock-gemini',candidates:[{finishReason:'STOP',content:{role:'model',parts:[{text:JSON.stringify(value)}]}}],
    usageMetadata:{promptTokenCount:1,candidatesTokenCount:1}});
}
const store=new Store(join(process.env.DATA_DIR,'inbox.sqlite'));
const model=new Gemini({GEMINI_API_KEY:'local-test-placeholder'},providerReply);
makeApp(new Inbox(store,model,knowledgeClient(process.env.KNOWLEDGE_URL))).listen(Number(process.env.PORT),'127.0.0.1');
