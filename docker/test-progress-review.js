const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context={window:{}};vm.createContext(context);
vm.runInContext(fs.readFileSync('apps/saeenaria_portal/saeenaria_portal/public/js/progress-review.js','utf8'),context);
const policy=context.window.PortalProgressReview,input={},help={};
for(const mandatory of [1,'1']){
 policy.configure({require_manager_review:mandatory,review_requested:0},input,help);
 assert.equal(input.checked,true);assert.equal(input.disabled,true);
 assert.match(help.textContent,/الزامی/);assert.equal(policy.request(input),0);
}
policy.configure({require_manager_review:0,review_requested:1},input,help);
assert.equal(input.checked,true);assert.equal(input.disabled,true);assert.equal(policy.request(input),0);
for(const empty of [0,'0',null,undefined]){
 policy.configure({require_manager_review:empty,review_requested:empty},input,help);
 assert.equal(input.checked,false);assert.equal(input.disabled,false);
 assert.equal(policy.request(input),0);input.checked=true;assert.equal(policy.request(input),1);
}
console.log('PASS effective review requirement, sticky request, optional request and resetting dialog');
