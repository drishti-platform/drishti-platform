// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The dashboard page: <rachana-view> from the Rachana package, reading the consumer's files through the package's static host.

import { installStaticHost } from '/rachana-release/rachana/src/static_files_host.js';
installStaticHost({ base: '/consumer/data', runtime: new URL('/rachana-release/rachana/rachana.runtime.js', location.href).href });
await import('/rachana-release/rachana/src/rachana_view.js');

const view = document.getElementById('board');
view.addEventListener('rachana-view:ready', () => { document.body.dataset.ready = 'yes'; });
view.addEventListener('rachana-view:error', (e) => { document.body.dataset.failed = String(e.detail.error); });
view.sutra = await (await fetch('/consumer/desk.sutra.yaml')).text();
view.setAttribute('data', '/consumer/data');
