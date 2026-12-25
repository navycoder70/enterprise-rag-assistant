import "zone.js";
import "@angular/compiler";
import { Component } from "@angular/core";
import { bootstrapApplication } from "@angular/platform-browser";

class Desk {
  data = { documents: [], history: [], user: "", model: "" };
  busy = false;
  status = "";
  ngOnInit() {
    this.run(async () => {});
  }

  async api(path: string, method = "GET", payload?: unknown) {
    const upload = payload instanceof FormData;
    const response = await fetch("/api/" + path, {
      method,
      headers: upload
        ? { "X-Desk": "1" }
        : { "X-Desk": "1", "Content-Type": "application/json" },
      body: upload ? payload : JSON.stringify(payload),
    });
    const result = await response.json().catch(() => null);
    if (!response.ok)
      throw Error(
        typeof result?.detail === "string"
          ? result.detail
          : "İşlem tamamlanamadı. Servisi ve girdiyi kontrol et.",
      );
    return result;
  }

  async run(task: () => Promise<unknown>) {
    if (this.busy) return;
    this.busy = true;
    this.status = "";
    try {
      await task();
      this.data = await this.api("desk");
    } catch (error) {
      this.status = String(error instanceof Error ? error.message : error);
    } finally {
      this.busy = false;
    }
  }

  reload() {
    this.run(async () => {});
  }
  upload(input: HTMLInputElement) {
    const file = input.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    input.value = "";
    this.run(() => this.api("documents", "POST", form));
  }
  sample() {
    const form = new FormData();
    form.append(
      "file",
      new Blob([
        "Standart kargo teslimat süresi 3 iş günüdür. Hasarlı paketler için aynı gün destek kaydı açılır. İade talebi ürün tesliminden itibaren 14 gün içinde oluşturulur. İade kodu 48 saat geçerlidir.",
      ]),
      "operasyon.txt",
    );
    this.run(() => this.api("documents", "POST", form));
  }
  ask(input: HTMLInputElement) {
    const question = input.value.trim();
    if (!question) return;
    this.run(async () => {
      await this.api("ask", "POST", { question });
      input.value = "";
    });
  }
  share(doc: string, reader: string, allow: boolean) {
    this.run(() =>
      this.api("documents/" + doc + "/permission", "PUT", {
        reader: reader.trim(),
        allow,
      }),
    );
  }
  rate(id: string, rating: number) {
    this.run(() => this.api("answers/" + id + "/rating", "PUT", { rating }));
  }
}

Component({
  standalone: true,
  selector: "desk-app",
  template: `
  <aside>
    <div class="logo"><span>◈</span> Atlas</div>
    <div class="row"><h2>Belgeler</h2><button (click)="reload()" [disabled]="busy">Yenile</button></div>
    <input hidden type="file" #file accept=".pdf,.docx,.xlsx,.txt" (change)="upload(file)">
    <button class="upload" (click)="file.click()" [disabled]="busy">＋ Belge yükle</button>
    <small>PDF · DOCX · XLSX · TXT · 5 MB</small>
    @for(doc of data.documents;track doc.id){
      <details><summary>{{doc.name}}</summary>
      <small>{{doc.parts}} parça · {{doc.mine?'Sahibisin':'Seninle paylaşıldı'}}</small>
      @if(doc.mine){
        <input #reader aria-label="Okuyucu kodu" placeholder="Okuyucu kodu">
        <button (click)="share(doc.id,reader.value,true)" [disabled]="busy">Erişim ver</button>
        @for(r of doc.readers;track r){
        <div class="row">{{r.slice(0,10)}}… <button (click)="share(doc.id,r,false)" [disabled]="busy">İptal et</button></div>
        }
      }</details>
    }
    <details class="identity"><summary>Okuyucu kodum</summary>
      <p>Paylaşım için bu kodu belge sahibine ilet. Erişim bu tarayıcının çerezine bağlı.</p>
      <input readonly #code [value]="data.user" (click)="code.select()" aria-label="Kendi okuyucu kodun">
    </details>
  </aside>
  <main>
    <header class="row"><strong>Bilgi merkezi</strong><small>{{data.model}}</small></header>
    <section>
    <div class="kicker">BELGE ASİSTANI</div>
    <h1>Belgelerine sor.</h1>
    <p>Yanıtı kaynağıyla birlikte incele. Her soru erişebildiğin belgelerde bağımsız olarak aranır.</p>
    @if(!data.documents.length){
      <button (click)="sample()" [disabled]="busy">Örnek operasyon belgesi ekle</button>
    }
    <form (submit)="$event.preventDefault();ask(query)">
       <input #query aria-label="Soru" maxlength="600" placeholder="İade kodu kaç saat geçerli?" [disabled]="busy">
       <button [disabled]="busy || !data.documents.length">Sor ↗</button>
    </form>
    <div role="status">{{busy?'İşleniyor…':status}}</div>
    @for(msg of data.history;track msg.id){
      <article>
        <h2>{{msg.question}}</h2>
        <p class="answer">{{msg.answer}}</p>
        @for(s of msg.sources;track $index){
        <details><summary>[{{$index+1}}] {{s.name}} · {{s.location}} · Parça {{s.number}}</summary>
        <blockquote>{{s.text}}</blockquote></details>
        }
        <div class="row"><small>{{msg.ms}} ms · {{msg.tokens}} LLM tokeni · {{msg.api_cost_usd}} USD API</small>
        <div><button [disabled]="busy" [attr.aria-pressed]="msg.rating===1" (click)="rate(msg.id,1)">Yararlı</button>
        <button [disabled]="busy" [attr.aria-pressed]="msg.rating===-1" (click)="rate(msg.id,-1)">Eksik</button></div></div>
      </article>
    }
    </section>
  </main>`,
})(Desk);
bootstrapApplication(Desk);
