"use client";



import { useSyncExternalStore } from "react";
import { getAuth, signInAnonymously } from "firebase/auth";
import {
  collection,
  doc,
  getDocs,
  getFirestore,
  orderBy,
  query,
  serverTimestamp,
  Timestamp,
  setDoc,
} from "firebase/firestore/lite";
import { firebaseApp } from "../firebase";
export const updatedAtFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function subscribeToConnectivity(onChange: () => void) {
  window.addEventListener("online", onChange);
  window.addEventListener("offline", onChange);
  return () => {
    window.removeEventListener("online", onChange);
    window.removeEventListener("offline", onChange);
  };
}

function isOnline() {
  return navigator.onLine;
}

export function useOnline() {
  return useSyncExternalStore(subscribeToConnectivity, isOnline, () => true);
}

let pendingDraftSession: Promise<string> | undefined;

function getDraftUid(): Promise<string> {
  pendingDraftSession ??= (async () => {
    const auth = getAuth(firebaseApp);
    await auth.authStateReady();
    if (!isOnline()) {
      throw new Error("Draft authentication interrupted by offline mode.");
    }
    return (auth.currentUser ?? (await signInAnonymously(auth)).user).uid;
  })().finally(() => {
    pendingDraftSession = undefined;
  });

  return pendingDraftSession;
}

function draftsCollection(uid: string) {
  return collection(getFirestore(firebaseApp), "users", uid, "drafts");
}

export async function loadDrafts() {
  const uid = await getDraftUid();
  if (!isOnline()) throw Error();
  const snapshot = await getDocs(query(draftsCollection(uid), orderBy("updatedAt", "desc")));
  return snapshot.docs.map(doc => {
    const {title, markdown, updatedAt} = doc.data();
    return {id:doc.id, title, markdown, updatedAt:updatedAt instanceof Timestamp ? updatedAt.toMillis() : null};
  });
}

export async function saveDraft(identifier:string, record:{title:string; markdown:string}) {
  const uid = await getDraftUid();
  if (!isOnline()) throw Error();
  await setDoc(doc(draftsCollection(uid),identifier), {...record,updatedAt:serverTimestamp()});
}
