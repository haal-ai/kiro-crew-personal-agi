import React from 'react';
import {createRoot} from 'react-dom/client';
import {Btn} from '@preview-host/ui';
import * as sdk from './preview_sdk.mjs';
globalThis.__kirocrew_modules={react:React,'@kirocrew/ui':{Btn},'@kirocrew/app-sdk':sdk};
const {default:PersonalHub}=await import('../ui/index.mjs');
createRoot(document.getElementById('root')).render(React.createElement(PersonalHub));
