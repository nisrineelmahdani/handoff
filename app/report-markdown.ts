export type Report = { title:string; body:string; filename:string; sections:Section[]; canSuggest:boolean };
export type Section = { label:string; present:boolean; updated?:string; range:{start:number; end:number} };
