import 'dotenv/config';

const API_URL = process.env.LUCID_API_URL || 'http://localhost:3001/api';
const SYSTEM_KEY = process.env.SYSTEM_API_KEY;

interface PostArgs {
  title: string;
  body: string;
  version?: string;
  category?: string;
  tags?: string;
  pinned?: boolean;
}

async function postNews(args: PostArgs) {
  const res = await fetch(API_URL + '/news', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-system-key': SYSTEM_KEY || '',
    },
    body: JSON.stringify(args),
  });
  const data = await res.json();
  if (!res.ok) {
    console.error('Failed:', data);
    process.exit(1);
  }
  console.log('Posted:', data.data?.title);
}

// Parse CLI args
const args: PostArgs = { title: '', body: '' };
for (let i = 2; i < process.argv.length; i++) {
  switch (process.argv[i]) {
    case '--title': args.title = process.argv[++i]; break;
    case '--body': args.body = process.argv[++i]; break;
    case '--version': args.version = process.argv[++i]; break;
    case '--category': args.category = process.argv[++i]; break;
    case '--tags': args.tags = process.argv[++i]; break;
    case '--pinned': args.pinned = true; break;
  }
}

if (!args.title || !args.body) {
  console.error('Usage: npx tsx tools/post-news.ts --title "Title" --body "Body"');
  process.exit(1);
}

postNews(args);
