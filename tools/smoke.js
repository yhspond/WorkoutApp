// 배포 전 자동 점검: node tools/smoke.js
// 저장소 최상위를 로컬 서버(8765)로 띄워 375×812 화면에서 라이트·다크 모드로 주요 동작을 확인해요.
// 실패하면 이유를 출력하고 종료 코드 1로 끝나요. 바깥 글꼴(cdn) 연결 실패는 무시해요.
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const PORT = 8765, URL = `http://localhost:${PORT}/`;
const fails = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); console.log(`${ok ? '  ok ' : '  FAIL'} ${msg}`); };

async function run(browser, scheme) {
  console.log(`[${scheme}]`);
  const ctx = await browser.newContext({ viewport: { width: 375, height: 812 }, colorScheme: scheme });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('console', m => { if (m.type() === 'error' && !/TUNNEL|net::ERR|Failed to load resource/.test(m.text())) errs.push(m.text()); });
  await p.goto(URL); await p.waitForTimeout(300);

  // 세 탭
  for (const t of ['calendar', 'workout', 'running']) {
    await p.click(`#tabs [data-t=${t}]`); await p.waitForTimeout(150);
    check(await p.evaluate(t => !document.querySelector({ calendar: '#v-cal', workout: '#v-ex', running: '#v-run' }[t]).hidden, t), `${t} 탭이 열림`);
  }

  // 달력 위 알림창: 보이면 글자와 버튼이 있어야 해요 (아이폰에서 글자가 비던 문제)
  check(await p.evaluate(() => { const b = document.querySelector('#bkBan'); return b.hidden || (document.querySelector('#bkTxt').textContent.trim().length > 0 && document.querySelector('#bkTxt').getBoundingClientRect().width > 40 && document.querySelectorAll('#bkBtns button').length === 2); }), '알림창 글자·버튼');
  // 운동 기록: 날짜 창 → 운동 기록 → 운동 추가 → 이름 자동 입력 → 저장 → 달력 통계
  await p.click('#tabs [data-t=calendar]'); await p.click('#bAdd'); await p.waitForTimeout(200);
  check(await p.textContent('#dyFree') === '운동 기록', "날짜 창 버튼 '운동 기록'");
  await p.click('#dyFree'); await p.click('#edAddEx'); await p.waitForTimeout(150);
  await p.locator('#pkList [data-addex]').first().click(); await p.waitForTimeout(150);
  check((await p.inputValue('#edName')).length > 0, '운동 이름 자동 입력');
  check(!(await p.isVisible('#edName')) && /기록 이름/.test(await p.textContent('#edNameRow')), '기록 이름은 한 줄로 표시');
  await p.fill('#edItems input[data-f="a"] >> nth=0', '20');
  await p.click('#edSave'); await p.waitForTimeout(200);
  await p.locator('#dDay [data-close]').click(); await p.waitForTimeout(150);
  check(/\d+일/.test(await p.textContent('#legend')), '달력 아래 부위별 통계');
  await p.evaluate(() => localStorage.setItem('wk.ui', JSON.stringify({ bk: '2000-01-01', snz: '9999-12-31' }))); await p.reload(); await p.waitForTimeout(200);
  check(await p.evaluate(() => !document.querySelector('#bkBan').hidden && /차례/.test(document.querySelector('#bkTxt').textContent)), '부위별 운동 안내');

  // 운동 기록에서 고르기: 전에 한 운동이 나오고 한 번에 추가
  await p.click('#bAdd'); await p.click('#dyFree'); await p.click('#edRecent'); await p.waitForTimeout(150);
  check(await p.textContent('#pkT') === '운동 기록에서 고르기' && await p.locator('#pkList [data-addex]').count() > 0, '운동 기록에서 고르기 목록');
  await p.locator('#pkList [data-addex]').first().click(); await p.waitForTimeout(150);
  check(await p.locator('#edItems .blk').count() === 1, '운동 기록에서 추가');
  await p.click('#edCancel'); await p.locator('#dDay [data-close]').click(); await p.waitForTimeout(100);
  // 직접 추가 운동: 만들기 → 수정 → 기록 변화 → 삭제
  await p.click('#bAdd'); await p.click('#dyFree'); await p.click('#edAddEx');
  await p.fill('#pkQ', '점검용 운동'); await p.waitForTimeout(150); await p.click('#pkCx');
  await p.click('#cxPart [data-p="팔"]'); await p.click('#cxSave'); await p.waitForTimeout(200);
  check((await p.locator('#edItems .blk h4').allTextContents()).includes('점검용 운동'), '직접 추가 운동이 기록에 들어감');
  await p.fill('#edItems input[data-f="a"] >> nth=0', '12'); await p.click('#edSave'); await p.waitForTimeout(150);
  await p.locator('#dDay [data-close]').click();
  await p.click('#tabs [data-t=workout]'); await p.fill('#exQ', '점검용'); await p.waitForTimeout(150);
  await p.locator('#exList .ex').first().click(); await p.waitForTimeout(150);
  check(/기록 변화/.test(await p.textContent('#inB')) && await p.locator('#inB .hbar').count() > 0, '운동 기록 변화 표시');
  await p.click('#inCxEd'); await p.fill('#cxName', '점검용 운동2'); await p.click('#cxSave'); await p.waitForTimeout(150);
  await p.fill('#exQ', '점검용 운동2'); await p.waitForTimeout(150);
  check(await p.locator('#exList .ex').count() === 1, '직접 추가 운동 수정');
  await p.locator('#exList .ex').first().click(); await p.click('#inCxDel'); await p.click('#inCxDel'); await p.waitForTimeout(150);
  await p.fill('#exQ', '점검용'); await p.waitForTimeout(150);
  check(await p.locator('#exList .ex').count() === 0, '직접 추가 운동 삭제');
  await p.fill('#exQ', '');

  // 운동 통계: 사람 모양, 부위 표, 운동별 추이 → 그래프
  await p.click('#tabs [data-t=workout]'); await p.locator('#exSeg [data-v="stat"]').click(); await p.waitForTimeout(200);
  check(await p.locator('#exStat .bodymap svg').count() === 2 && await p.locator('#exStat .prow').count() >= 6, '운동 통계 부위 지도·표');
  check((await p.locator('#exStat .bodymap svg').first().boundingBox()).width > 80, '사람 모양 크기');
  if (await p.locator('#exStat .trow').count()) { await p.locator('#exStat .trow').first().click(); await p.waitForTimeout(200); check(await p.locator('#hChart svg').count() === 1, '운동별 그래프'); await p.click('#dInfo [data-close]'); }
  await p.locator('#exSeg [data-v="lib"]').click();
  // 운동 목표: 부위 목표·운동 목표 추가 → 달력 알림이 목표 기준 → 삭제
  await p.click('#tabs [data-t=workout]'); await p.locator('#exSeg [data-v="goal"]').click(); await p.click('#goalAdd');
  await p.click('#glParts [data-p="등"]'); await p.click('#glPlus'); await p.click('#glSave'); await p.waitForTimeout(150);
  check(await p.locator('#exGoal .goal').count() === 1 && /주 3회/.test(await p.textContent('#exGoal .goal')), '부위 목표 추가');
  await p.click('#goalAdd'); await p.click('#glType [data-t="ex"]'); await p.fill('#glQ', '케틀벨 스윙'); await p.locator('#glList .glex').first().click();
  await p.click('#glMode [data-m="every"]'); await p.click('#glSave'); await p.waitForTimeout(150);
  check(await p.locator('#exGoal .goal').count() === 2, '운동 목표 추가');
  await p.click('#tabs [data-t=calendar]'); await p.waitForTimeout(150);
  check(/등|케틀벨 스윙/.test(await p.textContent('#bkTxt')), '알림이 목표 기준');
  await p.click('#tipGo'); await p.waitForTimeout(300);
  check(await p.evaluate(() => document.querySelector('#dEd').open), '알림에서 운동 시작');
  if (await p.evaluate(() => document.querySelector('#dPick').open)) await p.click('#dPick [data-close]');
  await p.click('#edCancel');
  await p.click('#tabs [data-t=workout]');
  for (let i = 0; i < 2; i++) { await p.locator('#exGoal .goal').first().click(); await p.click('#glDel'); await p.click('#glDel'); await p.waitForTimeout(150); }
  check(await p.locator('#exGoal .goal').count() === 0, '목표 삭제');
  await p.locator('#exSeg [data-v="lib"]').click();
  // 러닝: 대회 목록, 업데이트 날짜, 대회 창, 기록 추가
  await p.click('#tabs [data-t=running]'); await p.waitForTimeout(150);
  check(/최근 업데이트 \d{4}\.\d\d\.\d\d/.test(await p.locator('#runBody .note').first().textContent()), '대회 목록 업데이트 날짜');
  await p.locator('#runBody .race').first().click(); await p.waitForTimeout(150);
  check(await p.evaluate(() => document.querySelector('#dRace').open), '대회 창 열림');
  await p.click('#dRace [data-close]');
  await p.locator('#v-run button', { hasText: /^기록$/ }).first().click(); await p.click('#bAdd'); await p.waitForTimeout(150);
  await p.fill('#rqName', '점검 런'); await p.fill('#rqKm', '10'); await p.fill('#rqTime', '55:00');
  check(await p.locator('#rqPh [data-pick]').count() === 2, '기록증·기타 사진 칸');
  await p.click('#rqSave'); await p.waitForTimeout(200);
  check(await p.locator('#runBody .rec', { hasText: '점검 런' }).count() === 1, '러닝 기록 저장');

  // 설정: 백업 붙여넣기 가져오기
  await p.click('#bSet'); await p.waitForTimeout(150);
  check(await p.isVisible('#sFile') && await p.isVisible('#sPick') && await p.isVisible('#sCopy'), '백업 버튼(파일 저장·파일 열기·복사) 보임');
  await p.fill('#sIn', '```json\n{"run":[{"id":"smoke-1","src":"l","name":"가져온 런","d":"2026-01-01","km":5,"time":"30:00"}]}\n```');
  await p.click('#sImp'); await p.waitForTimeout(200);
  check(/합쳤어요/.test(await p.textContent('#toast')), '백업 가져오기');
  await p.click('#dSet [data-close]');

  check(errs.length === 0, `콘솔 오류 없음${errs.length ? ': ' + errs.join(' | ') : ''}`);
  await ctx.close();
}

(async () => {
  const srv = spawn('python3', ['-m', 'http.server', String(PORT)], { cwd: ROOT, stdio: 'ignore' });
  await new Promise(r => setTimeout(r, 800));
  const browser = await chromium.launch();
  try { for (const s of ['light', 'dark']) await run(browser, s); }
  catch (e) { fails.push('점검 중 멈춤: ' + e.message.split('\n')[0]); console.log('  FAIL', e.message.split('\n')[0]); }
  finally { await browser.close(); srv.kill(); }
  console.log(fails.length ? `\n실패 ${fails.length}개` : '\n모두 통과');
  process.exit(fails.length ? 1 : 0);
})();
