"""Grade 4 content, fixed-audio routing and playback race regression checks."""
import hashlib,json,os,re,unittest
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_level3_playback import MOCK
ROOT=Path(__file__).resolve().parents[1]
class Level4Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);cls.html=(ROOT/'level4.html').read_text()
 @classmethod
 def tearDownClass(cls):cls.browser.close();cls.pw.stop()
 def setUp(self):
  self.page=self.browser.new_page();self.errors=[];self.page.on('pageerror',lambda e:self.errors.append(str(e)));self.page.set_content(self.html.replace('<body>','<body>'+MOCK,1))
 def tearDown(self):self.page.close();self.assertEqual(self.errors,[])
 def ev(self,s):return self.page.evaluate(s)
 def test_content_routes_and_source_integrity(self):
  rows=self.ev('DATA');self.assertEqual([r['no'] for r in rows],list(range(1,1001)));self.assertEqual(self.page.locator('article.card').count(),1000);self.assertEqual(self.page.locator('.category').count(),15)
  saved=json.loads((ROOT/'study/HSK3.0_4급_1000단어_학습데이터.json').read_text());self.assertEqual(rows,saved)
  m=json.loads((ROOT/'audio/level4-natural/manifest.json').read_text());self.assertEqual(m['voice_id'],'6c364011f30747c9a0a89eec3787cadc');self.assertEqual(len(m['clips']),2000)
  self.assertEqual({(c['no'],c['kind']) for c in m['clips']},{(n,k) for n in range(1,1001) for k in ['word','example']})
  routes=self.ev('FIXED_AUDIO')
  for c in m['clips']:
   self.assertEqual(c['display_text'],rows[c['no']-1]['word' if c['kind']=='word' else 'example']);self.assertEqual(routes[str(c['no'])][c['kind']],c['file']);self.assertEqual(hashlib.sha256((ROOT/c['file']).read_bytes()).hexdigest(),c['sha256'])
  for s in m['sources']:self.assertEqual(hashlib.sha256((ROOT/s['file']).read_bytes()).hexdigest(),s['sha256'])
 def test_repeat_speed_pause_resume_and_end_selection(self):
  self.page.locator('#startNo').fill('1000');self.page.locator('#wordRepeat').select_option('2');self.page.locator('#sentenceRepeat').select_option('1');self.page.locator('#speechRate').select_option('0.9');self.page.locator('#playAllBoth').click()
  self.assertTrue(self.ev('state.currentAudio.src.endsWith("1000-word.mp3")'));self.assertEqual(self.ev('state.currentAudio.playbackRate'),.9)
  self.ev('togglePause()');self.assertTrue(self.ev('state.currentAudio.paused'));self.ev('togglePause()');self.assertFalse(self.ev('state.currentAudio.paused'))
  for count in [2,3]:
   self.ev('state.currentAudio.onended()');self.page.wait_for_function('(n)=>window.__audios.length===n',arg=count)
  self.assertTrue(self.ev('state.currentAudio.src.endsWith("1000-example.mp3")'));self.ev('state.currentAudio.onended()');self.page.wait_for_function('!state.speaking');self.assertTrue(self.page.locator('#pauseResume').is_disabled())
 def test_stale_callbacks_stop_and_audio_failure(self):
  self.ev('playQueue([{no:1,audio:fixedAudio(1,"word")}],"old");playQueue([{no:2,audio:fixedAudio(2,"word")}],"new")');self.ev('window.__audios[0].onended();window.__audios[0].onerror()');self.assertTrue(self.ev('state.currentAudio.src.endsWith("0002-word.mp3")'))
  self.ev('state.currentAudio.onerror()');self.assertFalse(self.ev('state.speaking'));self.assertIn('2번',self.page.locator('#status').inner_text());self.assertEqual(self.ev('window.__utterances.length'),0)
  self.ev('playQueue([{no:3,audio:fixedAudio(3,"word")}],"stop");stopPlayback()');self.assertFalse(self.ev('state.speaking'));self.assertTrue(self.page.locator('.play').first.is_enabled())
 def test_one_character_word_is_spoken_slowly_once(self):
  self.ev('playQueue([{no:9,kind:"word",text:"嗯",audio:fixedAudio(9,"word")},{no:10,kind:"word",text:"祝",audio:fixedAudio(10,"word")}],"short")')
  self.page.wait_for_function('window.__utterances.some(u => u.text==="嗯")')
  spoken=self.ev('window.__utterances.find(u => u.text==="嗯")')
  self.assertEqual(spoken['rate'],0.48)
  self.assertEqual(spoken['pitch'],1)
  self.assertEqual(spoken['volume'],1)
  self.assertEqual(self.ev('window.__audios.length'),0)
  self.ev('''() => {
    const utterance = window.__utterances.find(u => u.text==="嗯");
    const start = performance.now();
    const original = performance.now.bind(performance);
    performance.now = () => start;
    utterance.onstart();
    performance.now = () => start + 120;
    utterance.onend();
    performance.now = original;
  }''')
  self.page.wait_for_function('window.__utterances.some(u => u.text==="祝")', timeout=2000)
  self.assertEqual(self.ev('window.__utterances.filter(u => u.text==="嗯").length'),1)
  self.assertEqual(self.ev('window.__utterances.find(u => u.text==="祝").rate'),0.35)
  self.ev('stopPlayback()')
 def test_quiet_fallback_clip_is_boosted_to_normal_peak(self):
  self.ev('''() => {
    window.__gains = [];
    class FakeCtx {
      get state() { return 'running'; }
      resume() { return Promise.resolve(); }
      decodeAudioData() { return Promise.resolve({ getChannelData: () => new Float32Array([0.25, -0.25, 0.1]) }); }
      createMediaElementSource() { return { connect(node) { return node; } }; }
      createGain() { const gain = { gain: { value: 0 }, connect() {} }; window.__gains.push(gain); return gain; }
    }
    window.AudioContext = FakeCtx;
    window.webkitAudioContext = FakeCtx;
    window.fetch = () => Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)) });
    Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: undefined });
  }''')
  self.ev('playQueue([{no:9,kind:"word",text:"嗯",audio:"clip.mp3"}],"slow")')
  self.page.wait_for_function('window.__gains.length===1')
  self.assertAlmostEqual(self.ev('window.__gains[0].gain.value'), 0.89/0.25, places=2)
  self.assertEqual(self.ev('state.currentAudio.playbackRate'), 0.5)
  self.assertFalse(self.ev('state.currentAudio.paused'))
  self.ev('stopPlayback()')
  self.ev('studyAudioCtx.decodeAudioData = () => Promise.resolve({ getChannelData: () => new Float32Array([0.95, -0.4]) })')
  self.ev('playQueue([{no:10,kind:"word",text:"祝",audio:"loud.mp3"}],"loud")')
  self.page.wait_for_function('state.currentAudio && state.currentAudio.src==="loud.mp3" && !state.currentAudio.paused')
  self.assertEqual(self.ev('window.__gains.length'), 1)
 def test_search_and_visibility(self):
  self.page.locator('#search').fill('差（一）点儿');self.assertEqual(self.page.locator('article.card').count(),1)
  for button,selector in [('pinyinToggle','.pinyin'),('meaningToggle','.meaning'),('translationToggle','.translation')]:
   self.page.locator('#'+button).click();self.assertEqual(self.page.locator(selector+':not(.hidden)').count(),0)
  self.page.locator('#startNo').fill('749.5');self.ev('selectedItems()');self.assertEqual(self.page.locator('#startNo').input_value(),'749')
if __name__=='__main__':unittest.main()
