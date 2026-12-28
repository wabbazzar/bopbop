// Read the same Study queue as Quizly, including library decks, custom
// decks, exclusions and the learner's rollover hour. Export no card text.
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { readFileSync } from 'node:fs';

const [directory, path] = process.argv.slice(2);
const user = JSON.parse(readFileSync(0, 'utf8'));
const require = createRequire(resolve(directory, 'package.json'));
const {buildStudyDigest} = await import(pathToFileURL(resolve(directory, 'reminders/studyDigest.js')));
const Database = require('better-sqlite3');
const db = new Database(path, { readonly: true, fileMustExist: true });
const queue = db.transaction(() => {
  if (!db.prepare('SELECT 1 FROM users WHERE id=?').get(user)) throw Error('Missing mapping');
  return buildStudyDigest(db, user);
})();
db.close();
const decks = queue.decks.slice(0, 101).map(d => ({
  id: d.deckId, title: d.name.slice(0, 150), due: d.dueCount, fresh: d.newCount
}));
console.log(JSON.stringify({
  decks, active: queue.activeDeckCount, due: queue.dueCount,
  ready: queue.dueNowCount, fresh: queue.newCount,
  activity: Array.isArray(queue.week) ? {
    streakDays: queue.streakDays,
    reviewedYesterday: queue.reviewedYesterday,
    week: queue.week.map(({ key, studied }) => ({ key, studied }))
  } : undefined
}));
