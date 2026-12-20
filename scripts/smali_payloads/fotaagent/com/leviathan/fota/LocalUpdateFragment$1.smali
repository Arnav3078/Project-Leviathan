.class public Lcom/leviathan/fota/LocalUpdateFragment$1;
.super Ljava/lang/Object;

# interfaces
.implements Landroid/content/DialogInterface$OnClickListener;


# instance fields
.field final synthetic val$context:Landroid/content/Context;

.field final synthetic val$path:Ljava/lang/String;


# direct methods
.method public constructor <init>(Landroid/content/Context;Ljava/lang/String;)V
    .registers 3

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    iput-object p1, p0, Lcom/leviathan/fota/LocalUpdateFragment$1;->val$context:Landroid/content/Context;

    iput-object p2, p0, Lcom/leviathan/fota/LocalUpdateFragment$1;->val$path:Ljava/lang/String;

    return-void
.end method


# virtual methods
.method public onClick(Landroid/content/DialogInterface;I)V
    .registers 4

    iget-object v0, p0, Lcom/leviathan/fota/LocalUpdateFragment$1;->val$context:Landroid/content/Context;

    iget-object v1, p0, Lcom/leviathan/fota/LocalUpdateFragment$1;->val$path:Ljava/lang/String;

    invoke-static {v0, v1}, Lcom/leviathan/fota/LocalUpdateFragment;->flashZip(Landroid/content/Context;Ljava/lang/String;)V

    return-void
.end method
