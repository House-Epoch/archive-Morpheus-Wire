import {verifyInstalledRelease} from '../studio/installed-release.mjs';

console.log(JSON.stringify(await verifyInstalledRelease(process.argv[2])));
