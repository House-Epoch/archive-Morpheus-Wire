const crypto = require('node:crypto');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');

function issueCapability(root, job, manifest, version) {
  const {DatabaseSync} = require('node:sqlite');
  const directory=path.join(process.env.LOCALAPPDATA || os.homedir(),'Morpheus Wire');
  fs.mkdirSync(directory,{recursive:true});
  const db=new DatabaseSync(path.join(directory,'media-approvals.sqlite3'));
  const nonce=crypto.randomBytes(32).toString('hex');
  try {
    db.exec('PRAGMA busy_timeout=10000');
    db.exec('CREATE TABLE IF NOT EXISTS card_capabilities (hash TEXT PRIMARY KEY, root TEXT, job TEXT, manifest TEXT, version INTEGER, expires REAL, used INTEGER NOT NULL DEFAULT 0)');
    db.prepare('INSERT INTO card_capabilities(hash,root,job,manifest,version,expires) VALUES(?,?,?,?,?,?)').run(crypto.createHash('sha256').update(nonce).digest('hex'),root,job,manifest,version,Date.now()/1000+30);
  } finally {db.close();}
  return nonce;
}

// Only the UI host owns these short-lived challenges. They are never exposed
// in the MCP catalog, project files, chat tools, or environment.
function createMediaApproval({engine, verifiedPath}) {
  const cards = new Map();
  return {
    async list({projectDir}) {
      const inspection = await verifiedPath(projectDir);
      const result = await engine(['-m', 'contracts.local_media_host'], {input:JSON.stringify({action:'cards',projectDir:inspection.path})});
      return {...result,cards:result.cards.map(card=>{
        const key=path.resolve(inspection.path)+'|'+card.job_id;
        let entry=cards.get(key);
        if (!entry || entry.hash!==card.manifest_hash || entry.version!==card.version || entry.expires<Date.now()) {
          entry={hash:card.manifest_hash,version:card.version,expires:Date.now()+300000,challenge:crypto.randomBytes(32).toString('hex')};
          cards.set(key,entry);
        }
        return {...card,challenge:entry.challenge};
      })};
    },
    async confirm({projectDir,job_id,manifest_hash,expected_version,challenge}) {
      const inspection=await verifiedPath(projectDir);
      const key=path.resolve(inspection.path)+'|'+job_id, entry=cards.get(key);
      if (!entry || typeof challenge!=='string' || challenge.length!==64 ||
          !crypto.timingSafeEqual(Buffer.from(challenge),Buffer.from(entry.challenge)) ||
          entry.hash!==manifest_hash || entry.version!==expected_version || entry.expires<Date.now()) throw Error('Approval card expired or changed. Reload the card.');
      cards.delete(key);
      const capability=issueCapability(inspection.path,job_id,manifest_hash,expected_version);
      return engine(['-m','contracts.local_media_host'],{input:JSON.stringify({action:'confirm',projectDir:inspection.path,job_id,manifest_hash,expected_version,capability})});
    },
  };
}
module.exports={createMediaApproval};
