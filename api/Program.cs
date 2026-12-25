using System.Security.Cryptography;
using System.Text;

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.ConfigureKestrel(server => server.Limits.MaxRequestBodySize = 5_100_000);
builder.Services.AddHttpClient("knowledge", client =>
{
    client.BaseAddress = new Uri(builder.Configuration["AI_URL"] ?? "http://127.0.0.1:8100");
    client.Timeout = TimeSpan.FromMinutes(3);
});
var app = builder.Build();
app.UseDefaultFiles();
app.UseStaticFiles();

app.MapMethods("/api/{**path}", ["GET", "PUT", "POST"], async (HttpContext ctx, IHttpClientFactory factory) =>
{
    var request = ctx.Request;
    if (request.Method != "GET" && request.Headers["X-Desk"] != "1")
        return Results.StatusCode(403);
    if (!request.Cookies.TryGetValue("desk", out var secret) || secret.Length != 64)
    {
        secret = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        ctx.Response.Cookies.Append("desk", secret, new CookieOptions {
            HttpOnly = true, IsEssential = true, SameSite = SameSiteMode.Strict,
            Secure = request.IsHttps, MaxAge = TimeSpan.FromDays(30), Path = "/"
        });
    }
    var workspace = Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(secret)));
    using var upstream = new HttpRequestMessage(new HttpMethod(request.Method), request.Path.Value);
    upstream.Headers.Add("X-Workspace", workspace);
    if (request.Method != "GET")
    {
        upstream.Content = new StreamContent(request.Body);
        upstream.Content.Headers.TryAddWithoutValidation("Content-Type", request.ContentType);
    }
    try
    {
        using var response = await factory.CreateClient("knowledge").SendAsync(upstream, ctx.RequestAborted);
        ctx.Response.Headers.CacheControl = "no-store";
        return Results.Content(await response.Content.ReadAsStringAsync(), "application/json",
            statusCode: (int)response.StatusCode);
    }
    catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
    {
        app.Logger.LogWarning(ex, "Knowledge service unavailable");
        return Results.Json(new { detail = "Belge servisine ulaşılamadı." }, statusCode: 503);
    }
});
app.Run();
