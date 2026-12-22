import {
  CustomProvider,
  getToken,
  initializeAppCheck,
  ReCaptchaEnterpriseProvider,
  type AppCheck,
} from "firebase/app-check";
import {
  getAI,
  getGenerativeModel,
  GoogleAIBackend,
  InferenceMode,
  InferenceSource,
} from "firebase/ai";
import { firebaseApp } from "../firebase";

const testPrompt = "Reply with: Handoff is ready.";

let cloudAppCheck: AppCheck | undefined;

function getCloudAppCheck(): AppCheck {
  if (cloudAppCheck) return cloudAppCheck;

  if (process.env.NODE_ENV === "development" && window.location.hostname === "localhost") {
    const debugGlobal = globalThis as typeof globalThis & {
      FIREBASE_APPCHECK_DEBUG_TOKEN?: boolean;
    };
    debugGlobal.FIREBASE_APPCHECK_DEBUG_TOKEN = true;

    cloudAppCheck = initializeAppCheck(firebaseApp, {
      provider: new CustomProvider({
        getToken: async () => {
          throw new Error("This provider requires localhost App Check debug mode.");
        },
      }),
    });
  } else {
    const siteKey = process.env.NEXT_PUBLIC_FIREBASE_APPCHECK_SITE_KEY?.trim();
    if (!siteKey) throw new Error("Missing reCAPTCHA Enterprise site key for Firebase App Check.");

    cloudAppCheck = initializeAppCheck(firebaseApp, {
      provider: new ReCaptchaEnterpriseProvider(siteKey),
    });
  }

  return cloudAppCheck;
}

async function getCloudModel(systemInstruction?: string, json = false) {
  await getToken(getCloudAppCheck());

  const ai = getAI(firebaseApp, { backend: new GoogleAIBackend() });
  return getGenerativeModel(ai, {
    mode: InferenceMode.ONLY_IN_CLOUD,
    inCloudParams: {
      model: "gemini-3.5-flash-lite",
      systemInstruction,
      generationConfig: json ? { responseMimeType: "application/json" } : undefined,
    },
  });
}

export async function testCloudAI() {
  try {
    const model = await getCloudModel();
    const result = await model.generateContent(testPrompt);

    console.log("Inference source:", result.response.inferenceSource);
    console.log("Model reply:", result.response.text());
  } catch (error) {
    console.error("Cloud AI test failed", error);
  }
}

export type Request = {
  operation: string; instructions: string; payload: string; json?: boolean;
  schema?: Record<string,unknown>;
};

type LocalSession = {
  prompt(text:string, options?:{responseConstraint:Record<string,unknown>}):Promise<string>;
  destroy():void;
};
type TextOptions = {expectedInputs:TextSpec[]; expectedOutputs:TextSpec[]};
type TextSpec = {type:"text"; languages:string[]};
type PromptAPI = {
  availability(options:TextOptions):Promise<string>;
  create(options:TextOptions & {
    initialPrompts:{role:"system";content:string}[];
    monitor:(monitor:{addEventListener:(type:"downloadprogress",cb:(e:{loaded:number})=>void)=>void})=>void;
  }):Promise<LocalSession>;
};

async function localInference(request:Request,current:()=>boolean,progress:(n:number)=>void) {
  const api = (globalThis as typeof globalThis & {LanguageModel?:PromptAPI}).LanguageModel;
  if (!api) return {failure:"missing"};
  const text:TextSpec = {type:"text",languages:["en"]};
  const options = {expectedInputs:[text],expectedOutputs:[text]};
  let phase = "availability";
  let session:LocalSession|undefined;
  try {
    const status = await api.availability(options);
    if (status==="unavailable") return {failure:"unavailable"};
    if (!current()) return {};
    phase = status==="available" ? "initialization" : "download";
    session = await api.create({...options,
      initialPrompts:[{role:"system",content:request.instructions}],
      monitor:monitor=>monitor.addEventListener("downloadprogress",e=>{if(current())progress(e.loaded);}),
    });
    if (!current()) return {};
    phase = "inference";
    const value = await session.prompt(request.payload,
      request.schema ? {responseConstraint:request.schema} : undefined);
    return value?.trim() ? {value} : {failure:"empty"};
  } catch {
    // Exceptions may contain input data. Only forward an allowlisted phase.
    return {failure:phase};
  } finally {
    session?.destroy();
  }
}

export async function infer(request:Request,current:()=>boolean,progress:(n:number)=>void) {
  if (request.operation === "device") return localInference(request,current,progress);
  if (request.operation !== "cloud") return {failure:"initialization"};
  let phase = "initialization";
  try {
    const model = await getCloudModel(request.instructions,request.json);
    if (!current()) return {};
    phase = "inference";
    const {response} = await model.generateContent(request.payload);
    if (response.inferenceSource !== InferenceSource.IN_CLOUD) return {failure:"source"};
    const value = response.text();
    return value.trim() ? {value} : {failure:"empty"};
  } catch {
    return {failure:phase};
  }
}

export async function testLocalAI() {
  const result = await localInference({operation:"device",payload:testPrompt,
    instructions:"Reply in English."},()=>true,()=>{});
  console.log("Gemini Nano diagnostic:",result.failure ?? "response received");
}
