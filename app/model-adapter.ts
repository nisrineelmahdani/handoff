import { initializeApp } from "firebase/app";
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

function getOnDeviceAI() {
  // Keep cloud AI's cached App Check binding independent of local inference.
  const app = initializeApp(firebaseApp.options, "handoff-on-device");
  return getAI(app, { backend: new GoogleAIBackend() });
}

function deviceModel(instructions: string) {
  return getGenerativeModel(getOnDeviceAI(), {
    mode: InferenceMode.ONLY_ON_DEVICE,
    onDeviceParams: {createOptions: {
      initialPrompts: [{role:"system", content:[{type:"text", value:instructions}]}],
    }},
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

export async function testLocalAI() {
  try {
    const model = getGenerativeModel(getOnDeviceAI(), {
      mode: InferenceMode.ONLY_ON_DEVICE,
    });

    await model.initializeDeviceModel();
    const result = await model.generateContent(testPrompt);

    console.log("Inference source:", result.response.inferenceSource);
    console.log("Model reply:", result.response.text());
  } catch (error) {
    console.error("Local AI test failed", error);
  }
}

export type Request = {
  operation: string; instructions: string; payload: string; json?: boolean;
};

export async function infer(request: Request, current: () => boolean, progress: (value:number) => void) {
  const local = request.operation === "device";
  const model = local ? deviceModel(request.instructions) : await getCloudModel(request.instructions, request.json);
  if (local) await model.initializeDeviceModel(progress);
  if (!current()) return null;
  const {response} = await model.generateContent(request.payload);
  const expected = local ? InferenceSource.ON_DEVICE : InferenceSource.IN_CLOUD;
  return response.inferenceSource === expected ? response.text() : null;
}
