from port_ocean.context.ocean import ocean

from actions.add_thread_labels_executor import AddThreadLabelsExecutor
from actions.add_thread_note_executor import AddThreadNoteExecutor
from actions.assign_thread_executor import AssignThreadExecutor
from actions.change_thread_priority_executor import ChangeThreadPriorityExecutor
from actions.create_thread_executor import CreateThreadExecutor
from actions.link_thread_executor import LinkThreadExecutor
from actions.mark_customer_as_spam_executor import MarkCustomerAsSpamExecutor
from actions.mark_thread_done_executor import MarkThreadDoneExecutor
from actions.mark_thread_todo_executor import MarkThreadTodoExecutor
from actions.reply_to_thread_executor import ReplyToThreadExecutor
from actions.send_discussion_message_executor import SendDiscussionMessageExecutor
from actions.set_thread_fields_executor import SetThreadFieldsExecutor
from actions.unassign_thread_executor import UnassignThreadExecutor


def register_action_executors() -> None:
    """Register all Plain action executors."""
    ocean.register_action_executor(CreateThreadExecutor())
    ocean.register_action_executor(ReplyToThreadExecutor())
    ocean.register_action_executor(AddThreadNoteExecutor())
    ocean.register_action_executor(MarkThreadDoneExecutor())
    ocean.register_action_executor(MarkThreadTodoExecutor())
    ocean.register_action_executor(AssignThreadExecutor())
    ocean.register_action_executor(UnassignThreadExecutor())
    ocean.register_action_executor(ChangeThreadPriorityExecutor())
    ocean.register_action_executor(AddThreadLabelsExecutor())
    ocean.register_action_executor(SetThreadFieldsExecutor())
    ocean.register_action_executor(SendDiscussionMessageExecutor())
    ocean.register_action_executor(LinkThreadExecutor())
    ocean.register_action_executor(MarkCustomerAsSpamExecutor())
