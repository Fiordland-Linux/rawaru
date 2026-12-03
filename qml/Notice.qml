import QtQuick

Card {
    id: notice

    property string title
    property string body
    property string actionText
    property bool danger: false
    property bool busy: false

    signal action

    implicitHeight: Math.max(88, col.implicitHeight + 40)
    color: danger ? Theme.alpha(Theme.errorContainer, 0.45) : Theme.cardFill

    LoadingIndicator {
        id: spinner
        visible: notice.busy
        x: 20
        anchors.verticalCenter: parent.verticalCenter
        width: 40
        height: 40
    }

    Column {
        id: col
        anchors.left: spinner.visible ? spinner.right : parent.left
        anchors.leftMargin: spinner.visible ? 16 : 24
        anchors.right: act.visible ? act.left : parent.right
        anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4
        Txt {
            width: parent.width
            visible: notice.title !== ""
            text: notice.title
            role: Theme.titleM
            color: notice.danger ? Theme.error : Theme.inkSurface
            wrapMode: Text.WordWrap
        }
        Txt {
            width: parent.width
            visible: notice.body !== ""
            text: notice.body
            role: Theme.bodyM
            color: Theme.inkSurfaceVariant
            wrapMode: Text.WordWrap
        }
    }

    PillButton {
        id: act
        visible: notice.actionText !== ""
        anchors.right: parent.right
        anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        variant: "outlined"
        text: notice.actionText
        onClicked: notice.action()
    }
}
