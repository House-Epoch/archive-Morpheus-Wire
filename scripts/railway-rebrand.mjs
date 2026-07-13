/**
 * Rename spatiallang-spatial Railway project/services to SpatialLang branding.
 * Does not print secret values.
 */
import fs from 'node:fs';
import path from 'node:path';

const API = 'https://backboard.railway.com/graphql/v2';
const PROJECT_ID = 'c6c10bf6-d34b-45ab-a3fb-3b41dc871681';
const SPATIAL_SERVICE_ID = '489aeeda-52ca-455a-966d-94d548c0e0bc';
const DELIVERY_SERVICE_ID = '899b592d-e927-49da-8b3e-99b9a5b20fa2';

function token() {
  const cfg = JSON.parse(
    fs.readFileSync(path.join(process.env.USERPROFILE, '.railway', 'config.json'), 'utf8'),
  );
  return cfg.user.token || cfg.user.accessToken;
}

async function gql(query, variables) {
  const res = await fetch(API, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: 'Bearer ' + token(),
    },
    body: JSON.stringify({ query, variables }),
  });
  const json = await res.json();
  if (json.errors?.length) {
    const msg = json.errors.map((e) => e.message).join('; ');
    throw new Error(msg);
  }
  return json.data;
}

const project = await gql(
  `mutation projectUpdate($id: String!, $input: ProjectUpdateInput!) {
    projectUpdate(id: $id, input: $input) { id name description }
  }`,
  {
    id: PROJECT_ID,
    input: {
      name: 'SpatialLang',
      description:
        'SpatialLang — SpatialLang spatial language compiler + camera-visible labeled 3D viewer (migrated from spatiallang-spatial)',
    },
  },
);
console.log('project:', project.projectUpdate.name);

try {
  const spatial = await gql(
    `mutation serviceUpdate($id: String!, $input: ServiceUpdateInput!) {
      serviceUpdate(id: $id, input: $input) { id name }
    }`,
    { id: SPATIAL_SERVICE_ID, input: { name: 'spatiallang' } },
  );
  console.log('service:', spatial.serviceUpdate.name);
} catch (error) {
  console.error('spatial rename failed:', error.message);
}

try {
  const delivery = await gql(
    `mutation serviceUpdate($id: String!, $input: ServiceUpdateInput!) {
      serviceUpdate(id: $id, input: $input) { id name }
    }`,
    { id: DELIVERY_SERVICE_ID, input: { name: 'spatiallang-delivery' } },
  );
  console.log('service:', delivery.serviceUpdate.name);
} catch (error) {
  console.error('delivery rename failed:', error.message);
}
